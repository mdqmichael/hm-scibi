"""Script de auditoria e verificacao de integridade do dataset gerado pelo ETL."""

import json
import os
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JSON_PATH = os.path.join(ROOT, "docs", "data", "ppg_bi_data.json")
XLSX_PATH = os.path.join(ROOT, "exports", "relatorio_ppg_capes.xlsx")
CSV_PATH = os.path.join(ROOT, "exports", "producoes_capes.csv")

with open(JSON_PATH, "r", encoding="utf-8") as f:
    data = json.load(f)

meta = data["meta"]
prods = data["producoes"]
linhas = data["linhas_pesquisa"]
docs = data["docentes"]

print("=== AUDITORIA PPG-BI CAPES ===")
print(f"JSON size: {os.path.getsize(JSON_PATH) / (1024 * 1024):.2f} MB")
print(f"XLSX exists: {os.path.exists(XLSX_PATH)} ({os.path.getsize(XLSX_PATH) / 1024:.1f} KB)")
print(f"CSV exists:  {os.path.exists(CSV_PATH)} ({os.path.getsize(CSV_PATH) / 1024:.1f} KB)")
print("Counts:", meta["counts"])

print("\n=== LINHAS DE PESQUISA DETECTADAS (FOCO HORLLYS / SOLANGE) ===")
for lp in linhas:
    if lp["is_linha_foco"]:
        print(
            f"  [FOCO] {lp['programa_short']} | {lp['linha_pesquisa']} | "
            f"total={lp['total_producoes']} art={lp['artigos']} sw={lp['softwares']} "
            f"pat={lp['patentes']} rt2526={lp['prod_2025_2026']} pts={lp['pontos_capes']}"
        )

print("\n=== TODAS AS LINHAS DE PESQUISA ===")
for lp in linhas:
    tag = "*" if lp["is_linha_foco"] else " "
    print(
        f"  [{tag}] {lp['programa_short']} | {lp['linha_pesquisa']} | "
        f"proj={lp['qtd_projetos']} total={lp['total_producoes']} art={lp['artigos']} "
        f"sw={lp['softwares']} pat={lp['patentes']} rt2526={lp['prod_2025_2026']} pts={lp['pontos_capes']}"
    )

print("\n=== DOCENTES FOCO ===")
for d in docs:
    if d["is_foco"]:
        print(
            f"  {d['nome']} | {d['programa_short']} ({d['ies_polo']}) | ORCID={d['orcid']} | "
            f"total={d['total_producoes']} art={d['artigos']} sw={d['softwares']} "
            f"pat={d['patentes']} rt2526={d['prod_2025_2026']} pts={d['pontos_capes']} | linhas={d['linhas_pesquisa']}"
        )

print("\n=== POR ANO E FONTE ===")
by_yf = Counter((p["ano"], p["fonte"]) for p in prods)
for k in sorted(by_yf):
    print(f"  {k}: {by_yf[k]}")

print("\n=== EXEMPLOS SOFTWARES / PATENTES NAS LINHAS FOCO ===")
ptt_foco = [p for p in prods if p["is_linha_foco"] and (p["is_software"] or p["is_patente"])]
print(f"Total Softwares+Patentes nas linhas foco: {len(ptt_foco)}")
for p in ptt_foco[:10]:
    print(f"  [{p['ano']}] {p['subtipo']} | {p['programa_short']} | {p['titulo'][:75]} | reg={p['codigo_registro'] or p['registro_software']} | docs={p['docentes'][:2]}")

print("\n=== EXEMPLOS TEMPO REAL 2025-2026 (DOCENTES FOCO) ===")
rt_foco = [p for p in prods if p["ano"] >= 2025 and p["is_docente_foco"]]
for p in rt_foco:
    print(f"  [{p['ano']}] {p['programa_short']} | {p['estrato']} | {p['titulo'][:75]} | {p['veiculo']} | docs={p['docentes']}")
