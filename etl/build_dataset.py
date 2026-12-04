"""
Orquestrador principal do ETL PPG-BI CAPES.

Fluxo 100% gratuito (executavel localmente e via GitHub Actions):
1. Descobre automaticamente o ciclo mais recente nos Dados Abertos da CAPES (API CKAN v3).
2. Faz streaming seletivo dos CSVs integrais (sem truncamento de 3.000 linhas) para os
   PPGs configurados em `config/programs.json` (BIONORTE + PPGAD Agroenergia Digital):
   - Programas (metadados oficiais)
   - Docentes (quadro, categorias, polos IES ex: UFT)
   - Projetos (mapeamento oficial das Linhas de Pesquisa)
   - Producoes Intelectuais (Bibliograficas, Tecnicas incl. Softwares DEAPLI e Patentes, Artisticas)
   - Autores (vinculo Docente, Discente, Egresso, Pos-Doc)
   - Detalhes Bibliograficos (Periodico, ISSN, DOI) e Tecnicos (Registro INPI, Inovacao, Complexidade)
3. Identifica automaticamente as Linhas de Pesquisa vinculadas aos docentes foco
   (Prof. Horllys Gomes Barreto e Profa. Solange Aparecida Sagio).
4. Enriquecimento OpenAlex + ORCID (gratuito):
   - Puxa producoes em TEMPO REAL (2025-2026) dos docentes foco e do polo UFT
   - Enriquece periodicos (via ISSN / source_id) com h-index, 2yr_mean_citedness e
     estimativa do Estrato CAPES Procedimento 1 (A1-A8)
5. Opcionalmente integra XMLs da RPI/INPI colocados em `data_inpi/` (softwares/patentes 2025-2026).
6. Calcula pontuacao CAPES configuravel e gera:
   - `docs/data/ppg_bi_data.json` (alimenta o Painel BI no GitHub Pages)
   - `exports/relatorio_ppg_capes.xlsx` (relatorio Excel multi-abas)
   - `exports/producoes_capes.csv` (CSV UTF-8 BOM padrao PT-BR)
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Dict, List, Set, Tuple

# Garante importacao correta ao executar `python etl/build_dataset.py`
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from etl.capes_client import CapesClient
from etl.excel_exporter import export_reports
from etl.inpi_client import fetch_latest_inpi_rpi_xmls, parse_inpi_rpi_xml_folder
from etl.openalex_client import OpenAlexClient, normalize_doi, normalize_text
from etl.scoring import DEFAULT_WEIGHTS, compute_capes_score

CONFIG_PATH = os.path.join(ROOT_DIR, "config", "programs.json")
OUT_JSON = os.path.join(ROOT_DIR, "docs", "data", "ppg_bi_data.json")
OUT_XLSX = os.path.join(ROOT_DIR, "exports", "relatorio_ppg_capes.xlsx")
OUT_CSV = os.path.join(ROOT_DIR, "exports", "producoes_capes.csv")
INPI_DIR = os.path.join(ROOT_DIR, "data_inpi")


def log(msg: str) -> None:
    print(f"[ETL {datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def main() -> None:
    t0 = time.time()
    cfg = load_config()
    capes = CapesClient()
    oa = OpenAlexClient()

    programs_cfg = cfg["programs"]
    prog_by_code = {p["code"]: p for p in programs_cfg}
    target_codes: Set[str] = set(prog_by_code.keys())
    focus_docentes_cfg = cfg.get("focus_docentes", [])
    focus_ids = {d["id_pessoa"] for d in focus_docentes_cfg}
    focus_names_norm = {normalize_text(d["name"]) for d in focus_docentes_cfg}
    weights = cfg.get("capes_weights", DEFAULT_WEIGHTS)
    inst_focus_sigla = (cfg.get("institution_focus", {}).get("sigla") or "UFT").upper()

    log("1/7 Descobrindo datasets mais recentes na API CKAN da CAPES...")
    slugs = capes.detect_latest_cycle_slugs()
    log(f"Datasets selecionados: programas={slugs['programas']}, producao={slugs['producao']}")

    def latest_year_resource(resources: List[dict]) -> dict:
        def sort_key(r: dict) -> Tuple[str, str]:
            name = r["name"]
            yrs = [y for y in ("2028", "2027", "2026", "2025", "2024", "2023", "2022", "2021") if y in name]
            return (yrs[0] if yrs else "0000", name)

        return sorted(resources, key=sort_key, reverse=True)[0]

    capes_online = True
    try:
        prog_res = latest_year_resource(capes.get_csv_resources(slugs["programas"]))
    except Exception as exc:
        if os.path.exists(OUT_JSON):
            capes_online = False
            log(f"AVISO: Portal CAPES indisponivel ({exc}). Usando base CAPES em cache de {OUT_JSON} e atualizando OpenAlex/INPI!")
        else:
            raise

    docentes_by_prog_person: Dict[Tuple[str, str], dict] = {}
    person_ies_map: Dict[str, str] = {}
    person_name_map: Dict[str, str] = {}
    projetos_por_linha: Dict[Tuple[str, str], int] = Counter()
    discentes_list: List[dict] = []
    student_names_by_prog: Dict[str, Set[str]] = defaultdict(set)
    producoes_map: Dict[str, dict] = {}
    capes_cycle_label = "2021 a 2024"

    if not capes_online:
        with open(OUT_JSON, "r", encoding="utf-8") as f:
            cached = json.load(f)
        capes_cycle_label = cached.get("meta", {}).get("capes_cycle_label", capes_cycle_label)
        for p in cached.get("programs", []):
            if p.get("code") in prog_by_code:
                prog_by_code[p["code"]].update(p)
        for d in cached.get("docentes", []):
            cd = d.get("cd_programa")
            idp = d.get("id_pessoa")
            if cd in prog_by_code and idp:
                docentes_by_prog_person[(cd, idp)] = d
                person_ies_map[idp] = d.get("ies_polo", "")
                person_name_map[idp] = d.get("nome", "")
        for lp in cached.get("linhas_pesquisa", []):
            projetos_por_linha[(lp["cd_programa"], lp["linha_pesquisa"])] = lp.get("qtd_projetos", 0)
        discentes_list = cached.get("discentes", [])
        for sd in discentes_list:
            student_names_by_prog[sd["cd_programa"]].add(normalize_text(sd.get("nome", "")))
        for rec in cached.get("producoes", []):
            if rec.get("fonte") == "CAPES_OFICIAL" and rec.get("capes_id"):
                producoes_map[rec["capes_id"]] = rec
        log(f"Cache CAPES carregado: {len(producoes_map)} producoes, {len(docentes_by_prog_person)} docentes, {len(discentes_list)} discentes.")
    else:
        # ------------------------------------------------------------------
        # 2. PROGRAMAS + DOCENTES + PROJETOS (ano mais recente do ciclo)
        # ------------------------------------------------------------------
        log("2/7 Extraindo Programas, Docentes e Projetos (Linhas de Pesquisa)...")

        doc_res_all = capes.get_csv_resources(slugs["docentes"])
        doc_res_latest = latest_year_resource(doc_res_all)
        proj_res_latest = latest_year_resource(capes.get_csv_resources(slugs["projetos"]))

        capes_cycle_label = prog_res.get("package_title", "[2021 a 2024]").split("]")[0].lstrip("[")

        # Programas
        for row in capes.stream_csv_filtered(prog_res["url"], "CD_PROGRAMA_IES", target_codes):
            cd = row["CD_PROGRAMA_IES"].strip()
            if cd in prog_by_code:
                prog_by_code[cd].update(
                    {
                        "nome_capes": row.get("NM_PROGRAMA_IES") or prog_by_code[cd]["display_name"],
                        "ies_sede": row.get("SG_ENTIDADE_ENSINO") or prog_by_code[cd].get("ies_sede"),
                        "area_avaliacao": row.get("NM_AREA_AVALIACAO") or prog_by_code[cd].get("area_avaliacao"),
                        "nota_capes": row.get("CD_CONCEITO_PROGRAMA") or prog_by_code[cd].get("nota_capes"),
                        "modalidade": row.get("NM_MODALIDADE_PROGRAMA") or prog_by_code[cd].get("modalidade"),
                        "grau": row.get("NM_GRAU_PROGRAMA") or "",
                        "uf": row.get("SG_UF_PROGRAMA") or "",
                        "an_base_ultima": row.get("AN_BASE") or "2024",
                    }
                )

        # Docentes (quadro mais recente)
        for row in capes.stream_csv_filtered(doc_res_latest["url"], "CD_PROGRAMA_IES", target_codes):
            cd = row["CD_PROGRAMA_IES"].strip()
            idp = (row.get("ID_PESSOA") or "").strip()
            nm = (row.get("NM_DOCENTE") or "").strip()
            ies = (row.get("SG_ENTIDADE_ENSINO") or "").strip()
            if not idp or not nm:
                continue
            person_ies_map[idp] = ies
            person_name_map[idp] = nm
            key = (cd, idp)
            docentes_by_prog_person[key] = {
                "id_pessoa": idp,
                "cd_programa": cd,
                "programa_short": prog_by_code[cd]["short_name"],
                "nome": nm,
                "ies_polo": ies,
                "categoria": (row.get("DS_CATEGORIA_DOCENTE") or "").strip(),
                "regime": (row.get("DS_REGIME_TRABALHO") or "").strip(),
                "bolsa_pq": (row.get("CD_CAT_BOLSA_PRODUTIVIDADE") or "").strip(),
                "an_titulacao": (row.get("AN_TITULACAO") or "").strip(),
                "ies_titulacao": (row.get("SG_IES_TITULACAO") or "").strip(),
                "is_foco": idp in focus_ids or normalize_text(nm) in focus_names_norm,
                "orcid": "",
                "openalex_id": "",
                "citacoes_openalex": 0,
                "works_openalex": 0,
            }

        log(f"Docentes carregados ({doc_res_latest['name']}): {len(docentes_by_prog_person)} vinculos.")

        # Projetos -> Contagem de projetos por Linha de Pesquisa
        for row in capes.stream_csv_filtered(proj_res_latest["url"], "CD_PROGRAMA_IES", target_codes):
            cd = row["CD_PROGRAMA_IES"].strip()
            lp = (row.get("NM_LINHA_PESQUISA") or "NÃO INFORMADA").strip()
            projetos_por_linha[(cd, lp)] += 1

        log(f"Linhas de pesquisa em projetos: {len(projetos_por_linha)}.")

        # Discentes 2021-2024 (Matriculados, Titulados, Tempo de Titulacao, Orientadores)
        log("2b/7 Extraindo Discentes, Orientacoes e Tempo Medio de Titulacao (CAPES 2021-2024)...")
        disc_res_all = capes.get_csv_resources(slugs["discentes"])
        discentes_map: Dict[Tuple[str, str], dict] = {}

        def disc_year_key(r: dict) -> str:
            for y in ("2021", "2022", "2023", "2024", "2025", "2026"):
                if y in r["name"]:
                    return y
            return "0000"

        for dres in sorted(disc_res_all, key=disc_year_key):
            for row in capes.stream_csv_filtered(dres["url"], "CD_PROGRAMA_IES", target_codes):
                cd = (row.get("CD_PROGRAMA_IES") or "").strip()
                idp = (row.get("ID_PESSOA") or "").strip()
                nm = (row.get("NM_DISCENTE") or "").strip()
                if not idp or not nm:
                    continue
                student_names_by_prog[cd].add(normalize_text(nm))
                an_base = int(row.get("AN_BASE") or 0)
                qt_mes_raw = (row.get("QT_MES_TITULACAO") or "").strip()
                try:
                    qt_mes = int(float(qt_mes_raw)) if qt_mes_raw and qt_mes_raw not in ("-", "NA") else None
                except ValueError:
                    qt_mes = None
                orient = (row.get("NM_ORIENTADOR_PRINCIPAL") or "").strip()
                if orient.upper() in ("NÃO SE APLICA", "NAO SE APLICA", "-"):
                    orient = ""
                discentes_map[(cd, idp)] = {
                    "id_pessoa": idp,
                    "cd_programa": cd,
                    "programa_short": prog_by_code[cd]["short_name"],
                    "nome": nm,
                    "ies_polo": (row.get("SG_ENTIDADE_ENSINO") or "").strip(),
                    "grau": (row.get("DS_GRAU_ACADEMICO_DISCENTE") or "").strip(),
                    "situacao": (row.get("NM_SITUACAO_DISCENTE") or "").strip(),
                    "ano_ultimo_registro": an_base,
                    "dt_matricula": (row.get("DT_MATRICULA_DISCENTE") or "")[:9],
                    "dt_situacao": (row.get("DT_SITUACAO_DISCENTE") or "")[:9],
                    "meses_titulacao": qt_mes,
                    "orientador": orient,
                    "titulo_tese": (row.get("NM_TESE_DISSERTACAO") or "").strip()
                    if (row.get("NM_TESE_DISSERTACAO") or "").strip().upper() not in ("NÃO SE APLICA", "NAO SE APLICA", "-")
                    else "",
                }

        discentes_list = sorted(
            discentes_map.values(),
            key=lambda x: ((x["ies_polo"] or "") != inst_focus_sigla, -x["ano_ultimo_registro"], x["nome"]),
        )
        log(f"Discentes unicos (2021-2024): {len(discentes_list)} | Polo {inst_focus_sigla}: {sum(1 for d in discentes_list if d['ies_polo'] == inst_focus_sigla)}")

        # ------------------------------------------------------------------
        # 3. PRODUCAO INTELECTUAL (Todos os subtipos relevantes 2021-2024)
        # ------------------------------------------------------------------
        log("3/7 Extraindo Producoes Intelectuais CAPES (Artigos, Livros, Anais, Softwares, Patentes, PTT)...")
        prod_resources = capes.get_csv_resources(
            slugs["producao"],
            exclude_contains=["ARTISTICA"],
        )

        def fetch_prod_csv(res: dict) -> List[dict]:
            rows_out = []
            for row in capes.stream_csv_filtered(res["url"], "CD_PROGRAMA_IES", target_codes):
                rows_out.append(row)
            return rows_out

        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = {pool.submit(fetch_prod_csv, r): r["name"] for r in prod_resources}
            for fut in as_completed(futs):
                rname = futs[fut]
                try:
                    rows = fut.result()
                    for row in rows:
                        pid = (row.get("ID_ADD_PRODUCAO_INTELECTUAL") or "").strip()
                        cd = (row.get("CD_PROGRAMA_IES") or "").strip()
                        if not pid or cd not in prog_by_code:
                            continue
                        subtipo = (row.get("NM_SUBTIPO_PRODUCAO") or "").strip()
                        tipo = (row.get("NM_TIPO_PRODUCAO") or "").strip()
                        lp = (row.get("NM_LINHA_PESQUISA") or "NÃO INFORMADA").strip()
                        sub_up = subtipo.upper()
                        producoes_map[pid] = {
                            "id": f"CAPES-{pid}",
                            "capes_id": pid,
                            "ano": int(row.get("AN_BASE") or 0),
                            "cd_programa": cd,
                            "programa_short": prog_by_code[cd]["short_name"],
                            "linha_pesquisa": lp,
                            "linha_origem": "OFICIAL_CAPES",
                            "projeto": (row.get("NM_PROJETO") or "").strip(),
                            "area_concentracao": (row.get("NM_AREA_CONCENTRACAO") or "").strip(),
                            "tipo": tipo,
                            "subtipo": subtipo,
                            "titulo": (row.get("NM_PRODUCAO") or "").strip(),
                            "veiculo": "",
                            "issn": "",
                            "doi": "",
                            "url": "",
                            "idioma": "",
                            "estrato": "NC",
                            "h_index_veiculo": None,
                            "citacoes": 0,
                            "acesso_aberto": False,
                            "is_software": ("APLICATIVO" in sub_up or "SOFTWARE" in sub_up),
                            "is_patente": ("PATENTE" in sub_up),
                            "registro_software": False,
                            "codigo_registro": "",
                            "ptt_qualidade": "",
                            "transf_tecnologica": False,
                            "glosa": str(row.get("IN_GLOSA") or "0").strip() in ("1", "S", "SIM", "TRUE"),
                            "vinculo_tcc": str(row.get("IN_PRODUCAO_COM_VINCULO_TCC") or "0").strip() in ("1", "S", "SIM"),
                            "fonte": "CAPES_OFICIAL",
                            "autores": [],
                            "docentes": [],
                            "docente_ids": [],
                            "polos_ies": [],
                            "tem_discente_ou_egresso": False,
                            "is_docente_foco": False,
                            "is_linha_foco": False,
                            "pontos_capes": 0.0,
                        }
                    if rows:
                        log(f"  + {rname}: {len(rows)} registros")
                except Exception as exc:
                    log(f"  ! Aviso ao ler {rname}: {exc}")

        log(f"Total producoes CAPES 2021-2024 capturadas: {len(producoes_map)}")

        # ------------------------------------------------------------------
        # 4. AUTORES (Vinculo Docente, Discente, Egresso, Polo IES)
        # ------------------------------------------------------------------
        log("4/7 Extraindo Autores das producoes (Docentes, Discentes, Egressos)...")
        autor_resources = capes.get_csv_resources(
            slugs["autor"],
            exclude_contains=["ARTISTICA"],
        )

        def fetch_autor_csv(res: dict) -> List[dict]:
            return list(capes.stream_csv_filtered(res["url"], "CD_PROGRAMA_IES", target_codes))

        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = {pool.submit(fetch_autor_csv, r): r["name"] for r in autor_resources}
            done_a = 0
            for fut in as_completed(futs):
                rname = futs[fut]
                done_a += 1
                try:
                    rows = fut.result()
                    for row in rows:
                        pid = (row.get("ID_ADD_PRODUCAO_INTELECTUAL") or "").strip()
                        rec = producoes_map.get(pid)
                        if not rec:
                            continue
                        nm_autor = (row.get("NM_AUTOR") or "").strip()
                        tp_autor = (row.get("TP_AUTOR") or "").strip().upper()
                        id_doc = (row.get("ID_PESSOA_DOCENTE") or "").strip()
                        if nm_autor and nm_autor not in rec["autores"]:
                            rec["autores"].append(nm_autor)
                        if tp_autor == "DOCENTE" or id_doc:
                            if nm_autor and nm_autor not in rec["docentes"]:
                                rec["docentes"].append(nm_autor)
                            if id_doc and id_doc not in rec["docente_ids"]:
                                rec["docente_ids"].append(id_doc)
                                ies_doc = person_ies_map.get(id_doc)
                                if ies_doc and ies_doc not in rec["polos_ies"]:
                                    rec["polos_ies"].append(ies_doc)
                            if id_doc in focus_ids or normalize_text(nm_autor) in focus_names_norm:
                                rec["is_docente_foco"] = True
                        if tp_autor in ("DISCENTE", "EGRESSO") or row.get("ID_PESSOA_DISCENTE") or row.get("ID_PESSOA_EGRESSO"):
                            rec["tem_discente_ou_egresso"] = True
                    if rows:
                        log(f"  + [{done_a}/{len(autor_resources)}] {rname}: {len(rows)} vinculos de autor")
                except Exception as exc:
                    log(f"  ! Aviso autor {rname}: {exc}")

        # ------------------------------------------------------------------
        # 5. DETALHES BIBLIOGRAFICOS & TECNICOS (ISSN, DOI, Softwares INPI, Patentes)
        # ------------------------------------------------------------------
        log("5/7 Extraindo Detalhes Bibliograficos (Periodicos/ISSN/DOI) e Tecnicos (Softwares/Patentes)...")
        det_bib_res = capes.get_csv_resources(
            slugs["detalhe_bib"],
            name_contains=["ARTPE", "LIVRO", "ANAIS"],
        )
        det_tec_res = capes.get_csv_resources(
            slugs["detalhe_tec"],
            name_contains=["DEAPLI", "PATENTE", "DESTEC", "DPRODU", "REPESQ", "SERVTEC", "DMDI", "OUTRO"],
        )

        def fetch_det_csv(res: dict) -> Tuple[str, List[dict]]:
            return res["name"], list(capes.stream_csv_filtered(res["url"], "CD_PROGRAMA_IES", target_codes))

        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(fetch_det_csv, r) for r in (det_bib_res + det_tec_res)]
            for fut in as_completed(futs):
                try:
                    rname, rows = fut.result()
                    if rows:
                        log(f"  + Detalhe {rname}: {len(rows)} registros")
                    for row in rows:
                        pid = (row.get("ID_ADD_PRODUCAO_INTELECTUAL") or "").strip()
                        rec = producoes_map.get(pid)
                        if not rec:
                            continue
                        veiculo = (
                            row.get("DS_TITULO_PERIODICO")
                            or row.get("NM_PERIODICO")
                            or row.get("NM_TITULO")
                            or row.get("DS_EVENTO")
                            or row.get("DS_EDITORA")
                            or row.get("DS_PLATAFORMA")
                            or row.get("DS_FINALIDADE")
                            or ""
                        ).strip()
                        if veiculo and not rec["veiculo"]:
                            rec["veiculo"] = veiculo
                        issn = (row.get("DS_ISSN") or row.get("DS_ISBN_ISSN") or "").strip()
                        if issn and not rec["issn"]:
                            rec["issn"] = issn
                        doi = normalize_doi(row.get("DS_DOI") or row.get("DS_URL_DOI") or "")
                        if doi and not rec["doi"]:
                            rec["doi"] = doi
                        url = (row.get("DS_URL") or "").strip()
                        if url and not rec["url"]:
                            rec["url"] = url
                        idioma = (row.get("DS_IDIOMA") or "").strip()
                        if idioma and not rec["idioma"]:
                            rec["idioma"] = idioma

                        reg_flag = (row.get("IN_REGISTRO_DEPOSITO") or "").strip().upper()
                        raw_cod_reg = (
                            row.get("DS_CODIGO_REGISTRO")
                            or row.get("NR_REG_DIREITO_AUTORAL")
                            or row.get("NR_DEPOSITO")
                            or row.get("DS_NUMERO_DEPOSITO")
                            or ""
                        ).strip()
                        cod_reg = "" if raw_cod_reg.upper() in ("", "-", "--", "NI", "N/A", "NA", "NÃO INFORMADO", "NAO INFORMADO", "SEM REGISTRO") else raw_cod_reg
                        if reg_flag in ("1", "S", "SIM", "TRUE") or cod_reg:
                            rec["registro_software"] = True
                        if cod_reg:
                            rec["codigo_registro"] = cod_reg
                        qual_parts = [
                            p
                            for p in [
                                row.get("DS_INOVACAO"),
                                row.get("DS_COMPLEXIDADE"),
                                row.get("DS_IMPACTO_NIVEL"),
                                row.get("DS_ESTAGIO_TECNOLOGIA"),
                            ]
                            if p and p.strip()
                        ]
                        if qual_parts:
                            rec["ptt_qualidade"] = " | ".join(qual_parts)
                        if (row.get("IN_TRANSF_TEC_CONHECIMENTO") or "").strip().upper() in ("1", "S", "SIM"):
                            rec["transf_tecnologica"] = True
                except Exception as exc:
                    log(f"  ! Aviso detalhe: {exc}")

    # ------------------------------------------------------------------
    # IDENTIFICACAO AUTOMATICA DAS LINHAS DE PESQUISA DOS DOCENTES FOCO
    # ------------------------------------------------------------------
    focus_lines_by_prog: Dict[str, Set[str]] = defaultdict(set)
    docente_lines_counter: Dict[Tuple[str, str], Counter] = defaultdict(Counter)

    for rec in producoes_map.values():
        cd = rec["cd_programa"]
        lp = rec["linha_pesquisa"]
        if lp and lp != "NÃO INFORMADA":
            if rec["is_docente_foco"]:
                focus_lines_by_prog[cd].add(lp)
            for id_doc in rec["docente_ids"]:
                docente_lines_counter[(cd, id_doc)][lp] += 1

    # Garante linhas conhecidas caso algum docente tenha mudado de linha recentemente
    if not focus_lines_by_prog["12001015038P1"]:
        focus_lines_by_prog["12001015038P1"].add(
            "BIOPROSPECÇÃO E DESENVOLVIMENTO DE BIOPROCESSOS E BIOPRODUTOS"
        )

    for rec in producoes_map.values():
        if rec["linha_pesquisa"] in focus_lines_by_prog.get(rec["cd_programa"], set()):
            rec["is_linha_foco"] = True
        if not rec["polos_ies"]:
            rec["polos_ies"] = [prog_by_code[rec["cd_programa"]].get("ies_sede", "")]

    log("Linhas de pesquisa identificadas para Prof. Horllys e Profa. Solange:")
    for cd, lps in focus_lines_by_prog.items():
        log(f"  * {prog_by_code[cd]['short_name']}: {sorted(lps)}")

    # ------------------------------------------------------------------
    # 6. ENRIQUECIMENTO OPENALEX (2025-2026 TEMPO REAL + ESTRATOS A1-A8)
    # ------------------------------------------------------------------
    log("6/7 Integrando OpenAlex (publicacoes 2025-2026 em tempo real + metricas Proc. 1 A1-A8)...")
    oa_cfg = cfg.get("openalex", {})
    rt_years = tuple(oa_cfg.get("realtime_years", [2025, 2026]))

    # Indexa DOIs e titulos normalizados ja presentes na CAPES para deduplicacao
    existing_dois = {rec["doi"] for rec in producoes_map.values() if rec["doi"]}
    existing_titles = {
        (rec["cd_programa"], normalize_text(rec["titulo"]))
        for rec in producoes_map.values()
        if rec["titulo"]
    }

    # Seleciona docentes para busca em tempo real 2025-2026:
    # 1) Docentes foco (Horllys e Solange)
    # 2) Todos os docentes do polo UFT em PPGAD e BIONORTE (para cobertura completa da UFT!)
    focus_cfg_by_id = {d["id_pessoa"]: d for d in focus_docentes_cfg}
    unique_people_to_sync: Dict[str, dict] = {}

    for (cd, idp), dinfo in docentes_by_prog_person.items():
        if dinfo["is_foco"] or (
            oa_cfg.get("enrich_all_uft_docentes", True)
            and (dinfo["ies_polo"] or "").upper() == inst_focus_sigla
        ):
            if idp not in unique_people_to_sync:
                fcfg = focus_cfg_by_id.get(idp, {})
                unique_people_to_sync[idp] = {
                    "id_pessoa": idp,
                    "nome": dinfo["nome"],
                    "orcid": fcfg.get("orcid"),
                    "openalex_id": fcfg.get("openalex_id"),
                    "ies_polo": dinfo["ies_polo"],
                    "is_foco": dinfo["is_foco"],
                    "programs": set(),
                }
            unique_people_to_sync[idp]["programs"].add(cd)

    log(f"Sincronizando {len(unique_people_to_sync)} docentes (foco + polo {inst_focus_sigla}) no OpenAlex...")

    all_productions: List[dict] = list(producoes_map.values())
    oa_added = 0

    for idp, pinfo in unique_people_to_sync.items():
        author_oa = oa.resolve_author(
            name=pinfo["nome"],
            orcid=pinfo.get("orcid"),
            openalex_id=pinfo.get("openalex_id"),
            institution_hint="Tocantins",
        )
        if not author_oa:
            continue

        aid = (author_oa.get("id") or "").replace("https://openalex.org/", "")
        orcid_val = (author_oa.get("orcid") or "").replace("https://orcid.org/", "")
        cites_total = int(author_oa.get("cited_by_count") or 0)
        works_total = int(author_oa.get("works_count") or 0)

        for cd in pinfo["programs"]:
            if (cd, idp) in docentes_by_prog_person:
                docentes_by_prog_person[(cd, idp)].update(
                    {
                        "orcid": orcid_val,
                        "openalex_id": aid,
                        "citacoes_openalex": cites_total,
                        "works_openalex": works_total,
                    }
                )

        works = oa.fetch_author_works(aid, years=(int(rt_years[0]), int(rt_years[1])))
        for w in works:
            title = (w.get("title") or "").strip()
            if not title:
                continue
            doi = normalize_doi(w.get("doi") or "")
            yr = int(w.get("publication_year") or 0)
            if yr < int(rt_years[0]):
                continue

            src_obj = (w.get("primary_location") or {}).get("source") or {}
            src_id = src_obj.get("id") or ""
            src_name = (src_obj.get("display_name") or "").strip()
            src_metrics = oa.get_source_metrics(src_id) if src_id else {}

            w_type = (w.get("type") or "article").lower()
            if w_type in ("article", "review", "editorial", "letter"):
                subtipo = "ARTIGO EM PERIÓDICO"
            elif w_type in ("book", "book-chapter", "monograph"):
                subtipo = "LIVRO"
            else:
                subtipo = "TRABALHO EM ANAIS"

            authors_list = [
                (au.get("author") or {}).get("display_name", "").strip()
                for au in (w.get("authorships") or [])
                if (au.get("author") or {}).get("display_name")
            ]

            # Vincula a cada programa em que o docente atua (com deduplicacao por PPG+DOI/titulo)
            for cd in sorted(pinfo["programs"]):
                t_key = (cd, normalize_text(title))
                if (doi and (cd, doi) in {(r["cd_programa"], r["doi"]) for r in all_productions if r["doi"]}) or (
                    t_key in existing_titles
                ):
                    # Se ja existe (ex: coautoria entre Horllys e Solange no mesmo PPG), apenas acrescenta o docente!
                    for existing in all_productions:
                        if existing["cd_programa"] == cd and (
                            (doi and existing["doi"] == doi)
                            or normalize_text(existing["titulo"]) == normalize_text(title)
                        ):
                            if pinfo["nome"] not in existing["docentes"]:
                                existing["docentes"].append(pinfo["nome"])
                            if idp not in existing["docente_ids"]:
                                existing["docente_ids"].append(idp)
                            if pinfo["is_foco"]:
                                existing["is_docente_foco"] = True
                            break
                    continue

                # Infere a Linha de Pesquisa predominante do docente neste PPG
                dom_lines = docente_lines_counter.get((cd, idp))
                if dom_lines:
                    inferred_lp = dom_lines.most_common(1)[0][0]
                elif focus_lines_by_prog.get(cd):
                    inferred_lp = sorted(focus_lines_by_prog[cd])[0]
                else:
                    inferred_lp = "NÃO INFORMADA"

                is_lf = inferred_lp in focus_lines_by_prog.get(cd, set())
                oa_id_short = (w.get("id") or "").replace("https://openalex.org/", "")
                has_student_coauthor = any(
                    normalize_text(au) in student_names_by_prog.get(cd, set())
                    for au in authors_list
                )

                rec = {
                    "id": f"OA-{cd}-{oa_id_short}",
                    "capes_id": "",
                    "ano": yr,
                    "cd_programa": cd,
                    "programa_short": prog_by_code[cd]["short_name"],
                    "linha_pesquisa": inferred_lp,
                    "linha_origem": "INFERIDA_DOCENTE",
                    "projeto": "",
                    "area_concentracao": "",
                    "tipo": "BIBLIOGRÁFICA",
                    "subtipo": subtipo,
                    "titulo": title,
                    "veiculo": src_metrics.get("source_name") or src_name,
                    "issn": src_metrics.get("issn_l") or "",
                    "doi": doi,
                    "url": f"https://doi.org/{doi}" if doi else (w.get("id") or ""),
                    "idioma": (w.get("language") or "").upper(),
                    "estrato": src_metrics.get("estrato_estimado") or "NC",
                    "h_index_veiculo": src_metrics.get("h_index"),
                    "citacoes": int(w.get("cited_by_count") or 0),
                    "acesso_aberto": bool((w.get("open_access") or {}).get("is_oa")),
                    "is_software": False,
                    "is_patente": False,
                    "registro_software": False,
                    "codigo_registro": "",
                    "ptt_qualidade": "",
                    "transf_tecnologica": False,
                    "glosa": False,
                    "vinculo_tcc": False,
                    "fonte": "OPENALEX_TEMPO_REAL",
                    "autores": authors_list,
                    "docentes": [pinfo["nome"]],
                    "docente_ids": [idp],
                    "polos_ies": [pinfo["ies_polo"] or inst_focus_sigla],
                    "tem_discente_ou_egresso": has_student_coauthor,
                    "is_docente_foco": pinfo["is_foco"],
                    "is_linha_foco": is_lf,
                    "pontos_capes": 0.0,
                }
                all_productions.append(rec)
                existing_titles.add(t_key)
                if doi:
                    existing_dois.add(doi)
                oa_added += 1

    log(f"Publicacoes em tempo real (2025-2026) adicionadas via OpenAlex: {oa_added}")

    # Enriquecimento de ISSNs dos artigos CAPES 2021-2024 (consultas unitarias sao GRATUITAS no OpenAlex!)
    if oa_cfg.get("enrich_journal_issns", True):
        issn_counts = Counter(
            rec["issn"]
            for rec in all_productions
            if rec["fonte"] == "CAPES_OFICIAL" and rec["issn"] and "ARTIGO" in rec["subtipo"].upper()
        )
        max_issns = int(oa_cfg.get("max_issns_per_run", 250))
        top_issns = [issn for issn, _ in issn_counts.most_common(max_issns)]
        log(f"Enriquecendo {len(top_issns)} periodicos (ISSNs) da base CAPES com metricas OpenAlex Proc. 1...")

        def lookup_issn(issn: str) -> Tuple[str, dict]:
            return issn, oa.get_source_by_issn(issn)

        issn_metrics_map: Dict[str, dict] = {}
        with ThreadPoolExecutor(max_workers=6) as pool:
            for issn, m in pool.map(lambda x: lookup_issn(x), top_issns):
                if m:
                    issn_metrics_map[issn] = m

        for rec in all_productions:
            if rec["fonte"] == "CAPES_OFICIAL" and rec["issn"] in issn_metrics_map:
                m = issn_metrics_map[rec["issn"]]
                rec["estrato"] = m.get("estrato_estimado") or rec["estrato"]
                rec["h_index_veiculo"] = m.get("h_index")
                rec["acesso_aberto"] = bool(m.get("is_oa"))
                if not rec["veiculo"] and m.get("source_name"):
                    rec["veiculo"] = m["source_name"]

    # Crawler automatico semanal RPI/INPI + leitura da pasta data_inpi/
    inpi_fetched = fetch_latest_inpi_rpi_xmls(INPI_DIR, max_editions=6)
    if inpi_fetched:
        log(f"Novos XMLs baixados da RPI/INPI (Secao VII): {inpi_fetched}")
    inpi_records = parse_inpi_rpi_xml_folder(
        INPI_DIR,
        institution_terms=cfg.get("institution_focus", {}).get("inpi_terms", ["UFT"]),
        docente_names=set(person_name_map.values()),
        min_year=2025,
    )
    if inpi_records:
        log(f"Registros INPI RPI (2025-2026) integrados: {len(inpi_records)}")
        for ir in inpi_records:
            cd = programs_cfg[1]["code"]  # PPGAD UFT como padrao se nao houver match explicito
            all_productions.append(
                {
                    "id": ir["id"],
                    "capes_id": "",
                    "ano": ir["ano"],
                    "cd_programa": cd,
                    "programa_short": prog_by_code[cd]["short_name"],
                    "linha_pesquisa": "TECNOLOGIA E INOVAÇÃO EM AGROENERGIA DIGITAL",
                    "linha_origem": "INPI_RPI",
                    "projeto": "",
                    "area_concentracao": "",
                    "tipo": "TÉCNICA",
                    "subtipo": ir["subtipo"],
                    "titulo": ir["titulo"],
                    "veiculo": f"RPI/INPI nº {ir['rpi']}",
                    "issn": "",
                    "doi": "",
                    "url": "https://busca.inpi.gov.br/",
                    "idioma": "PT",
                    "estrato": "NC",
                    "h_index_veiculo": None,
                    "citacoes": 0,
                    "acesso_aberto": True,
                    "is_software": "APLICATIVO" in ir["subtipo"],
                    "is_patente": "PATENTE" in ir["subtipo"],
                    "registro_software": True,
                    "codigo_registro": ir["codigo_registro"],
                    "ptt_qualidade": f"Certificado/Despacho RPI {ir['data_publicacao']}",
                    "transf_tecnologica": False,
                    "glosa": False,
                    "vinculo_tcc": False,
                    "fonte": "INPI_RPI",
                    "autores": ir["criadores"],
                    "docentes": ir["docentes_casados"],
                    "docente_ids": [],
                    "polos_ies": [inst_focus_sigla],
                    "tem_discente_ou_egresso": False,
                    "is_docente_foco": any(normalize_text(n) in focus_names_norm for n in ir["docentes_casados"]),
                    "is_linha_foco": True,
                    "pontos_capes": 0.0,
                }
            )

    # ------------------------------------------------------------------
    # 7. PONTUACAO CAPES, AGREGACOES E EXPORTACAO (JSON + EXCEL + CSV)
    # ------------------------------------------------------------------
    log("7/7 Calculando pontuacao CAPES, indicadores por Linha de Pesquisa/Docente e exportando...")
    for rec in all_productions:
        rec["pontos_capes"] = compute_capes_score(rec, weights)

    # Ordena do mais recente para o mais antigo
    all_productions.sort(key=lambda r: (-int(r.get("ano") or 0), -float(r.get("pontos_capes") or 0), r.get("titulo") or ""))

    # Agregacao por Linha de Pesquisa
    lp_agg: Dict[Tuple[str, str], dict] = {}
    for (cd, lp), q_proj in projetos_por_linha.items():
        lp_agg[(cd, lp)] = {
            "cd_programa": cd,
            "programa_short": prog_by_code[cd]["short_name"],
            "linha_pesquisa": lp,
            "is_linha_foco": lp in focus_lines_by_prog.get(cd, set()),
            "qtd_projetos": q_proj,
            "total_producoes": 0,
            "artigos": 0,
            "softwares": 0,
            "patentes": 0,
            "livros": 0,
            "prod_2025_2026": 0,
            "com_discente": 0,
            "pontos_capes": 0.0,
        }

    for rec in all_productions:
        key = (rec["cd_programa"], rec["linha_pesquisa"])
        if key not in lp_agg:
            lp_agg[key] = {
                "cd_programa": rec["cd_programa"],
                "programa_short": rec["programa_short"],
                "linha_pesquisa": rec["linha_pesquisa"],
                "is_linha_foco": rec["is_linha_foco"],
                "qtd_projetos": 0,
                "total_producoes": 0,
                "artigos": 0,
                "softwares": 0,
                "patentes": 0,
                "livros": 0,
                "prod_2025_2026": 0,
                "com_discente": 0,
                "pontos_capes": 0.0,
            }
        b = lp_agg[key]
        b["total_producoes"] += 1
        sub_up = rec["subtipo"].upper()
        if "ARTIGO" in sub_up:
            b["artigos"] += 1
        if rec["is_software"]:
            b["softwares"] += 1
        if rec["is_patente"]:
            b["patentes"] += 1
        if "LIVRO" in sub_up:
            b["livros"] += 1
        if rec["ano"] >= 2025:
            b["prod_2025_2026"] += 1
        if rec["tem_discente_ou_egresso"]:
            b["com_discente"] += 1
        b["pontos_capes"] = round(b["pontos_capes"] + rec["pontos_capes"], 2)

    linhas_list = sorted(
        lp_agg.values(),
        key=lambda x: (not x["is_linha_foco"], -x["pontos_capes"], -x["total_producoes"]),
    )

    # Agregacao por Docente
    doc_stats: Dict[Tuple[str, str], dict] = {}
    for (cd, idp), dinfo in docentes_by_prog_person.items():
        doc_stats[(cd, idp)] = {
            **dinfo,
            "linhas_pesquisa": [lp for lp, _ in docente_lines_counter.get((cd, idp), Counter()).most_common()],
            "total_producoes": 0,
            "artigos": 0,
            "softwares": 0,
            "patentes": 0,
            "prod_2025_2026": 0,
            "pontos_capes": 0.0,
        }

    for rec in all_productions:
        cd = rec["cd_programa"]
        for id_doc in rec["docente_ids"]:
            key = (cd, id_doc)
            if key not in doc_stats:
                continue
            ds = doc_stats[key]
            ds["total_producoes"] += 1
            if "ARTIGO" in rec["subtipo"].upper():
                ds["artigos"] += 1
            if rec["is_software"]:
                ds["softwares"] += 1
            if rec["is_patente"]:
                ds["patentes"] += 1
            if rec["ano"] >= 2025:
                ds["prod_2025_2026"] += 1
            ds["pontos_capes"] = round(ds["pontos_capes"] + rec["pontos_capes"], 2)

    docentes_list = sorted(
        doc_stats.values(),
        key=lambda x: (not x["is_foco"], (x["ies_polo"] or "") != inst_focus_sigla, -x["pontos_capes"]),
    )

    dataset = {
        "meta": {
            "project_name": cfg["project_name"],
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "capes_cycle_label": capes_cycle_label,
            "institution_focus": cfg["institution_focus"],
            "capes_slugs": slugs,
            "focus_docentes": focus_docentes_cfg,
            "focus_lines_by_prog": {k: sorted(v) for k, v in focus_lines_by_prog.items()},
            "capes_weights": weights,
            "counts": {
                "producoes": len(all_productions),
                "producoes_capes": sum(1 for r in all_productions if r["fonte"] == "CAPES_OFICIAL"),
                "producoes_openalex_2025_2026": sum(1 for r in all_productions if r["fonte"] == "OPENALEX_TEMPO_REAL"),
                "softwares": sum(1 for r in all_productions if r["is_software"]),
                "patentes": sum(1 for r in all_productions if r["is_patente"]),
                "docentes": len(docentes_list),
                "discentes": len(discentes_list),
                "linhas": len(linhas_list),
            },
        },
        "programs": list(prog_by_code.values()),
        "linhas_pesquisa": linhas_list,
        "docentes": docentes_list,
        "discentes": discentes_list,
        "producoes": all_productions,
    }

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(dataset, f, ensure_ascii=False, separators=(",", ":"))

    export_reports(dataset, OUT_XLSX, OUT_CSV)

    elapsed = round(time.time() - t0, 1)
    size_mb = round(os.path.getsize(OUT_JSON) / (1024 * 1024), 2)
    log(f"CONCLUIDO em {elapsed}s! JSON={size_mb} MB | Producoes={len(all_productions)} | Softwares={dataset['meta']['counts']['softwares']} | Patentes={dataset['meta']['counts']['patentes']} | 2025-2026={dataset['meta']['counts']['producoes_openalex_2025_2026']}")


if __name__ == "__main__":
    main()
