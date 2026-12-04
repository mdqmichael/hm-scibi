"""
Exportador oficial de relatorios em Excel (.xlsx multi-abas formatado) e CSV (UTF-8 BOM)
para coordenadores de Programas de Pos-Graduacao (CAPES).
"""

from __future__ import annotations

import csv
import os
from typing import Dict, List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


HEADER_FILL = PatternFill(start_color="0F2744", end_color="0F2744", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
SUBHEADER_FILL = PatternFill(start_color="E8F0FE", end_color="E8F0FE", fill_type="solid")
BOLD_FONT = Font(name="Calibri", size=11, bold=True, color="0F2744")


def _style_sheet(ws, headers: List[str], rows: List[List], col_widths: Dict[int, int] = None):
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    for r in rows:
        ws.append(r)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, len(rows) + 1)}"

    for col_idx in range(1, len(headers) + 1):
        letter = get_column_letter(col_idx)
        if col_widths and col_idx in col_widths:
            ws.column_dimensions[letter].width = col_widths[col_idx]
        else:
            max_len = len(str(headers[col_idx - 1]))
            for row_idx in range(2, min(len(rows) + 2, 200)):
                val = ws.cell(row=row_idx, column=col_idx).value
                if val is not None:
                    max_len = max(max_len, min(len(str(val)), 55))
            ws.column_dimensions[letter].width = min(max(max_len + 3, 12), 58)


def export_reports(dataset: dict, excel_path: str, csv_path: str) -> None:
    os.makedirs(os.path.dirname(excel_path), exist_ok=True)
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)

    wb = Workbook()
    meta = dataset.get("meta", {})
    programs = dataset.get("programs", [])
    linhas = dataset.get("linhas_pesquisa", [])
    docentes = dataset.get("docentes", [])
    discentes = dataset.get("discentes", [])
    producoes = dataset.get("producoes", [])

    # 1. Resumo Gerencial
    ws_res = wb.active
    ws_res.title = "Resumo_Gerencial"
    resumo_rows = [
        ["Projeto", meta.get("project_name", "PPG-BI CAPES")],
        ["Gerado em (UTC)", meta.get("generated_at", "")],
        ["Ciclo CAPES Detectado", meta.get("capes_cycle_label", "2021-2024")],
        ["Cobertura Tempo Real", "OpenAlex / ORCID (2025-2026) + INPI RPI (quando disponivel)"],
        ["Total de Producoes Unificadas", len(producoes)],
        ["Total de Artigos em Periodicos", sum(1 for p in producoes if "ARTIGO" in (p.get("subtipo") or "").upper())],
        ["Total de Softwares / Aplicativos", sum(1 for p in producoes if p.get("is_software"))],
        ["Total de Patentes", sum(1 for p in producoes if p.get("is_patente"))],
        ["Total Producoes 2025-2026 (Tempo Real)", sum(1 for p in producoes if int(p.get("ano") or 0) >= 2025)],
        ["Pontuacao CAPES Estimada Total", round(sum(float(p.get("pontos_capes") or 0) for p in producoes), 2)],
        ["", ""],
        ["PROGRAMAS MONITORADOS", "Codigo | IES | Area | Nota | Producoes | Softwares | Pontos"],
    ]
    for prog in programs:
        p_code = prog["code"]
        p_items = [x for x in producoes if x.get("cd_programa") == p_code]
        resumo_rows.append(
            [
                prog["short_name"],
                f"{p_code} | {prog.get('ies_sede')} | {prog.get('area_avaliacao')} | Nota {prog.get('nota_capes')} | "
                f"{len(p_items)} prod. | {sum(1 for x in p_items if x.get('is_software'))} softw. | "
                f"{round(sum(float(x.get('pontos_capes') or 0) for x in p_items), 1)} pts",
            ]
        )
    _style_sheet(ws_res, ["Indicador / Item", "Valor / Detalhe"], resumo_rows, {1: 40, 2: 80})

    # 2. Linhas de Pesquisa
    ws_lp = wb.create_sheet("Linhas_de_Pesquisa")
    lp_headers = [
        "Programa",
        "Codigo PPG",
        "Linha de Pesquisa",
        "Linha Foco (Horllys/Solange)",
        "Projetos (2024)",
        "Total Producoes",
        "Artigos",
        "Softwares",
        "Patentes",
        "Livros",
        "Prod. 2025-2026",
        "Com Discente/Egresso",
        "Pontuacao CAPES",
    ]
    lp_rows = [
        [
            l.get("programa_short"),
            l.get("cd_programa"),
            l.get("linha_pesquisa"),
            "SIM" if l.get("is_linha_foco") else "NAO",
            l.get("qtd_projetos", 0),
            l.get("total_producoes", 0),
            l.get("artigos", 0),
            l.get("softwares", 0),
            l.get("patentes", 0),
            l.get("livros", 0),
            l.get("prod_2025_2026", 0),
            l.get("com_discente", 0),
            l.get("pontos_capes", 0),
        ]
        for l in linhas
    ]
    _style_sheet(ws_lp, lp_headers, lp_rows, {3: 55})

    # 3. Indicadores Docentes
    ws_doc = wb.create_sheet("Indicadores_Docentes")
    doc_headers = [
        "Docente",
        "Docente Foco",
        "Programa",
        "IES / Polo",
        "Categoria",
        "Bolsa PQ",
        "ORCID",
        "Linhas de Pesquisa Vinculadas",
        "Total Producoes",
        "Artigos",
        "Softwares",
        "Patentes",
        "Prod. 2025-2026",
        "Citacoes OpenAlex",
        "Pontuacao CAPES",
    ]
    doc_rows = [
        [
            d.get("nome"),
            "SIM" if d.get("is_foco") else "NAO",
            d.get("programa_short"),
            d.get("ies_polo"),
            d.get("categoria"),
            d.get("bolsa_pq"),
            d.get("orcid") or "",
            " | ".join(d.get("linhas_pesquisa") or []),
            d.get("total_producoes", 0),
            d.get("artigos", 0),
            d.get("softwares", 0),
            d.get("patentes", 0),
            d.get("prod_2025_2026", 0),
            d.get("citacoes_openalex", 0),
            d.get("pontos_capes", 0),
        ]
        for d in docentes
    ]
    _style_sheet(ws_doc, doc_headers, doc_rows, {1: 36, 8: 55})

    # 4. Discentes e Orientacoes
    ws_disc = wb.create_sheet("Discentes_e_Orientacoes")
    disc_headers = [
        "Discente",
        "Programa",
        "IES / Polo",
        "Grau",
        "Situacao",
        "Ultimo Ano CAPES",
        "Data Matricula",
        "Data Situacao",
        "Meses p/ Titulacao",
        "Orientador Principal",
        "Titulo Tese / Dissertacao",
    ]
    disc_rows = [
        [
            x.get("nome"),
            x.get("programa_short"),
            x.get("ies_polo"),
            x.get("grau"),
            x.get("situacao"),
            x.get("ano_ultimo_registro"),
            x.get("dt_matricula") or "",
            x.get("dt_situacao") or "",
            x.get("meses_titulacao") if x.get("meses_titulacao") is not None else "",
            x.get("orientador") or "",
            x.get("titulo_tese") or "",
        ]
        for x in discentes
    ]
    _style_sheet(ws_disc, disc_headers, disc_rows, {1: 36, 10: 34, 11: 52})

    # 5. Softwares e Patentes (PTT)
    ws_ptt = wb.create_sheet("Softwares_e_Patentes")
    ptt_headers = [
        "Ano",
        "Programa",
        "Linha de Pesquisa",
        "Subtipo",
        "Titulo",
        "Autores / Docentes",
        "Registro / Deposito",
        "Codigo Registro",
        "Plataforma / Finalidade",
        "Inovacao / Complexidade",
        "Transf. Tecnologica",
        "Fonte",
        "Pontos CAPES",
    ]
    ptt_items = [p for p in producoes if p.get("is_software") or p.get("is_patente")]
    ptt_rows = [
        [
            p.get("ano"),
            p.get("programa_short"),
            p.get("linha_pesquisa"),
            p.get("subtipo"),
            p.get("titulo"),
            "; ".join(p.get("docentes") or p.get("autores") or []),
            "SIM" if p.get("registro_software") else "NAO/NA",
            p.get("codigo_registro") or "",
            p.get("veiculo") or "",
            p.get("ptt_qualidade") or "",
            "SIM" if p.get("transf_tecnologica") else "NAO",
            p.get("fonte"),
            p.get("pontos_capes", 0),
        ]
        for p in ptt_items
    ]
    _style_sheet(ws_ptt, ptt_headers, ptt_rows, {3: 42, 5: 55, 6: 42})

    # 5. Producoes Tempo Real 2025-2026
    ws_rt = wb.create_sheet("Producoes_2025_2026")
    rt_headers = [
        "Ano",
        "Programa",
        "Linha de Pesquisa",
        "Origem Linha",
        "Docentes Vinculados",
        "Tipo / Subtipo",
        "Titulo",
        "Periodico / Veiculo",
        "Estrato Est. (Proc. 1)",
        "Citacoes",
        "DOI",
        "Fonte",
        "Pontos CAPES",
    ]
    rt_items = [p for p in producoes if int(p.get("ano") or 0) >= 2025]
    rt_rows = [
        [
            p.get("ano"),
            p.get("programa_short"),
            p.get("linha_pesquisa"),
            p.get("linha_origem"),
            "; ".join(p.get("docentes") or []),
            p.get("subtipo"),
            p.get("titulo"),
            p.get("veiculo") or "",
            p.get("estrato") or "NC",
            p.get("citacoes") or 0,
            p.get("doi") or "",
            p.get("fonte"),
            p.get("pontos_capes", 0),
        ]
        for p in rt_items
    ]
    _style_sheet(ws_rt, rt_headers, rt_rows, {3: 42, 7: 55, 8: 38})

    # 6. Base Completa
    ws_all = wb.create_sheet("Base_Completa")
    all_headers = [
        "ID",
        "Ano",
        "Programa",
        "Codigo PPG",
        "Polos / IES",
        "Linha de Pesquisa",
        "Linha Foco",
        "Projeto",
        "Tipo",
        "Subtipo",
        "Titulo",
        "Veiculo / Periodico",
        "ISSN / ISBN",
        "DOI",
        "Estrato Est.",
        "Citacoes",
        "Acesso Aberto",
        "Docentes",
        "Todos Autores",
        "Com Discente/Egresso",
        "Registro Software/Patente",
        "Fonte",
        "Pontos CAPES",
    ]
    all_rows = [
        [
            p.get("id"),
            p.get("ano"),
            p.get("programa_short"),
            p.get("cd_programa"),
            "; ".join(p.get("polos_ies") or []),
            p.get("linha_pesquisa"),
            "SIM" if p.get("is_linha_foco") else "NAO",
            p.get("projeto") or "",
            p.get("tipo"),
            p.get("subtipo"),
            p.get("titulo"),
            p.get("veiculo") or "",
            p.get("issn") or "",
            p.get("doi") or "",
            p.get("estrato") or "NC",
            p.get("citacoes") or 0,
            "SIM" if p.get("acesso_aberto") else "NAO",
            "; ".join(p.get("docentes") or []),
            "; ".join(p.get("autores") or []),
            "SIM" if p.get("tem_discente_ou_egresso") else "NAO",
            p.get("codigo_registro") or "",
            p.get("fonte"),
            p.get("pontos_capes", 0),
        ]
        for p in producoes
    ]
    _style_sheet(ws_all, all_headers, all_rows, {6: 45, 11: 55, 12: 38})

    wb.save(excel_path)

    # CSV UTF-8 com BOM (abre perfeito no Excel em Portugues sem quebrar acentos)
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(all_headers)
        writer.writerows(all_rows)
