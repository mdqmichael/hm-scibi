"""
Gerador de Dossie Tecnico Executivo em PDF (A4) para Coordenadores de Pos-Graduacao.

Le os dados reais consolidados em `docs/data/ppg_bi_data.json`, monta um relatorio
HTML/CSS editorial de alta precisao com graficos SVG vetoriais inline e renderiza
o PDF final usando Chrome/Edge Headless (custo zero, sem dependencias nativas pesadas).
"""

from __future__ import annotations

import html
import json
import os
import shutil
import subprocess
import tempfile
from collections import Counter
from datetime import datetime
from typing import List, Tuple

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_JSON = os.path.join(ROOT_DIR, "docs", "data", "ppg_bi_data.json")
OUT_PDF = os.path.join(ROOT_DIR, "exports", "Dossie_Tecnico_HM_SciBI_UFT.pdf")
DOCS_PDF = os.path.join(ROOT_DIR, "docs", "data", "Dossie_Tecnico_HM_SciBI_UFT.pdf")


def find_browser() -> str:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("msedge") or "",
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    raise RuntimeError("Nenhum navegador Chrome/Edge encontrado para gerar PDF.")


def fmt_int(n: float) -> str:
    return f"{int(round(n)):,}".replace(",", ".")


def fmt_dec(n: float, dec: int = 1) -> str:
    s = f"{float(n):,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def esc(v: object) -> str:
    return html.escape(str(v if v is not None else ""))


def build_yearly_svg(year_counts: List[Tuple[int, int, int]]) -> str:
    """Gera grafico SVG vetorial de barras empilhadas por ano (CAPES vs OpenAlex 2025-2026)."""
    w, h = 440, 148
    pad_l, pad_r, pad_t, pad_b = 34, 12, 30, 24
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    max_val = max((c + o for _, c, o in year_counts), default=1) or 1
    max_val = int(((max_val + 49) // 50) * 50)
    bar_slot = plot_w / max(len(year_counts), 1)
    bar_w = bar_slot * 0.56

    parts = [
        f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" xmlns="http://www.w3.org/2000/svg" style="font-family:Inter,Segoe UI,sans-serif;">'
    ]
    # Grid lines
    for i in range(5):
        val = int(max_val * i / 4)
        y = pad_t + plot_h - (plot_h * i / 4)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{pad_l - 6}" y="{y + 3:.1f}" font-size="8.5" fill="#64748b" text-anchor="end">{val}</text>')

    for idx, (yr, c_cnt, oa_cnt) in enumerate(year_counts):
        x = pad_l + idx * bar_slot + (bar_slot - bar_w) / 2
        total = c_cnt + oa_cnt
        bar_h = (total / max_val) * plot_h
        y_top = pad_t + plot_h - bar_h
        color = "#059669" if yr >= 2025 else "#0f2744"
        parts.append(f'<rect x="{x:.1f}" y="{y_top:.1f}" width="{bar_w:.1f}" height="{max(bar_h, 1):.1f}" rx="4" fill="{color}"/>')
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{y_top - 4:.1f}" font-size="9" font-weight="700" fill="{color}" text-anchor="middle">{total}</text>'
        )
        lbl = f"{yr}*" if yr >= 2025 else str(yr)
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{h - 8}" font-size="9" font-weight="700" fill="#1e293b" text-anchor="middle">{lbl}</text>'
        )

    # Legend
    parts.append('<rect x="36" y="3" width="10" height="8" rx="2" fill="#0f2744"/>')
    parts.append('<text x="50" y="10" font-size="8.5" fill="#334155">CAPES Oficial (2021–2024)</text>')
    parts.append('<rect x="190" y="3" width="10" height="8" rx="2" fill="#059669"/>')
    parts.append('<text x="204" y="10" font-size="8.5" fill="#334155">OpenAlex Tempo Real (2025–2026*)</text>')
    parts.append("</svg>")
    return "".join(parts)


def build_strata_svg(strata_counts: List[Tuple[str, int]]) -> str:
    """Gera grafico SVG vetorial de estratos A1-A8 (Procedimento 1 CAPES via OpenAlex)."""
    w, h = 440, 148
    pad_l, pad_r, pad_t, pad_b = 32, 10, 30, 24
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    max_val = max((c for _, c in strata_counts), default=1) or 1
    max_val = int(((max_val + 49) // 50) * 50)
    bar_slot = plot_w / max(len(strata_counts), 1)
    bar_w = bar_slot * 0.62
    colors = {
        "A1": "#065f46",
        "A2": "#047857",
        "A3": "#0d9488",
        "A4": "#14b8a6",
        "A5": "#2563eb",
        "A6": "#3b82f6",
        "A7": "#64748b",
        "A8": "#94a3b8",
        "NC": "#cbd5e1",
    }

    parts = [
        f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" xmlns="http://www.w3.org/2000/svg" style="font-family:Inter,Segoe UI,sans-serif;">'
    ]
    for i in range(5):
        val = int(max_val * i / 4)
        y = pad_t + plot_h - (plot_h * i / 4)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{pad_l - 5}" y="{y + 3:.1f}" font-size="8.5" fill="#64748b" text-anchor="end">{val}</text>')

    for idx, (st, cnt) in enumerate(strata_counts):
        x = pad_l + idx * bar_slot + (bar_slot - bar_w) / 2
        bh = (cnt / max_val) * plot_h
        y = pad_t + plot_h - bh
        col = colors.get(st, "#64748b")
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(bh, 1):.1f}" rx="3.5" fill="{col}"/>')
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{y - 4:.1f}" font-size="8.5" font-weight="700" fill="#1e293b" text-anchor="middle">{cnt}</text>'
        )
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{h - 8}" font-size="9" font-weight="700" fill="#1e293b" text-anchor="middle">{st}</text>'
        )
    parts.append('<text x="34" y="10" font-size="8.3" fill="#334155">Artigos em Periódicos (Coordenados UFT) por Estrato Estimado — Proc. 1</text>')
    parts.append("</svg>")
    return "".join(parts)


def build_html(data: dict) -> str:
    meta = data["meta"]
    prods = data["producoes"]
    docs = data["docentes"]
    linhas_raw = data["linhas_pesquisa"]

    # Recortes UFT (Coordenados por Horllys & Solange)
    uft_all = [p for p in prods if "UFT" in (p.get("polos_ies") or [])]
    uft_bio = [p for p in uft_all if p["cd_programa"] == "12001015038P1"]
    uft_ppgad = [p for p in uft_all if p["cd_programa"] == "16003012005P0"]

    docs_bio_uft = [d for d in docs if d["cd_programa"] == "12001015038P1" and (d.get("ies_polo") or "").upper() == "UFT"]
    docs_ppgad_uft = [d for d in docs if d["cd_programa"] == "16003012005P0" and (d.get("ies_polo") or "").upper() == "UFT"]

    def summarize(items):
        art = [x for x in items if "ARTIGO" in (x.get("subtipo") or "").upper()]
        sw = [x for x in items if x.get("is_software")]
        pat = [x for x in items if x.get("is_patente")]
        liv = [x for x in items if "LIVRO" in (x.get("subtipo") or "").upper()]
        rt = [x for x in items if int(x.get("ano") or 0) >= 2025]
        disc = [x for x in items if x.get("tem_discente_ou_egresso")]
        a1a4 = [x for x in art if x.get("estrato") in ("A1", "A2", "A3", "A4")]
        oa = [x for x in art if x.get("acesso_aberto")]
        pts = sum(float(x.get("pontos_capes") or 0) for x in items)
        return {
            "total": len(items),
            "capes": len(items) - len(rt),
            "rt": len(rt),
            "art": len(art),
            "sw": len(sw),
            "pat": len(pat),
            "liv": len(liv),
            "disc": len(disc),
            "pct_disc": (len(disc) / len(items) * 100) if items else 0.0,
            "pct_a1a4": (len(a1a4) / len(art) * 100) if art else 0.0,
            "pct_oa": (len(oa) / len(art) * 100) if art else 0.0,
            "pts": pts,
        }

    s_uft = summarize(uft_all)
    s_bio = summarize(uft_bio)
    s_ppgad = summarize(uft_ppgad)
    s_rede = summarize(prods)

    # Yearly breakdown UFT
    year_counts = []
    for y in (2021, 2022, 2023, 2024, 2025, 2026):
        c_cnt = sum(1 for p in uft_all if p["ano"] == y and p["fonte"] == "CAPES_OFICIAL")
        oa_cnt = sum(1 for p in uft_all if p["ano"] == y and p["fonte"] != "CAPES_OFICIAL")
        year_counts.append((y, c_cnt, oa_cnt))

    # Strata breakdown UFT articles
    uft_art = [p for p in uft_all if "ARTIGO" in (p.get("subtipo") or "").upper()]
    st_counter = Counter(p.get("estrato") or "NC" for p in uft_art)
    strata_counts = [(st, st_counter.get(st, 0)) for st in ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "NC")]

    # Linhas de pesquisa UFT
    proj_map = {(l["cd_programa"], l["linha_pesquisa"]): l.get("qtd_projetos", 0) for l in linhas_raw}
    lp_uft = {}
    for p in uft_all:
        key = (p["cd_programa"], p["linha_pesquisa"])
        if key not in lp_uft:
            lp_uft[key] = {
                "prog": "BIONORTE-UFT" if p["cd_programa"] == "12001015038P1" else "PPGAD (UFT)",
                "linha": p["linha_pesquisa"],
                "proj": proj_map.get(key, 0),
                "total": 0,
                "art": 0,
                "sw": 0,
                "pat": 0,
                "rt": 0,
                "disc": 0,
                "pts": 0.0,
            }
        b = lp_uft[key]
        b["total"] += 1
        if "ARTIGO" in (p.get("subtipo") or "").upper():
            b["art"] += 1
        if p.get("is_software"):
            b["sw"] += 1
        if p.get("is_patente"):
            b["pat"] += 1
        if int(p.get("ano") or 0) >= 2025:
            b["rt"] += 1
        if p.get("tem_discente_ou_egresso"):
            b["disc"] += 1
        b["pts"] += float(p.get("pontos_capes") or 0)

    lp_uft_rows = sorted(lp_uft.values(), key=lambda x: (-x["pts"], -x["total"]))

    # Top docentes UFT (quadro 2024) + destaque de alertas
    all_uft_docs_sorted = sorted(
        docs_bio_uft + docs_ppgad_uft,
        key=lambda d: (-float(d.get("pontos_capes") or 0), -int(d.get("total_producoes") or 0)),
    )
    top_docs_bio = sorted(docs_bio_uft, key=lambda d: -float(d.get("pontos_capes") or 0))[:6]
    top_docs_ppgad = sorted(docs_ppgad_uft, key=lambda d: -float(d.get("pontos_capes") or 0))[:6]
    zero_docs = [d for d in (docs_bio_uft + docs_ppgad_uft) if int(d.get("total_producoes") or 0) == 0]
    zero_2526 = [d for d in (docs_bio_uft + docs_ppgad_uft) if int(d.get("prod_2025_2026") or 0) == 0]

    # Subtipos CAPES obtidos na base completa
    subtipo_counts = Counter(p.get("subtipo") or "OUTRO" for p in uft_all)
    top_subtipos = subtipo_counts.most_common(10)

    svg_yearly = build_yearly_svg(year_counts)
    svg_strata = build_strata_svg(strata_counts)

    gen_str = datetime.now().strftime("%d/%m/%Y às %H:%M")
    etl_str = meta.get("generated_at", "")[:10]

    def render_lp_rows():
        rows_html = []
        for r in lp_uft_rows:
            if r["total"] < 3 and r["linha"] == "PROCESSOS DE OBTENÇÃO DE BIOCOMBUSTÍVEIS E APROVEITAMENTO DE RESÍDUOS.":
                continue
            rows_html.append(
                f"""<tr>
                    <td><span class="tag {'tag-bio' if 'BIONORTE' in r['prog'] else 'tag-ppgad'}">{esc(r['prog'])}</span></td>
                    <td><strong>{esc(r['linha'])}</strong></td>
                    <td class="num">{fmt_int(r['proj'])}</td>
                    <td class="num"><strong>{fmt_int(r['total'])}</strong></td>
                    <td class="num">{fmt_int(r['art'])}</td>
                    <td class="num">{fmt_int(r['sw'])}</td>
                    <td class="num">{fmt_int(r['pat'])}</td>
                    <td class="num em">{fmt_int(r['rt'])}</td>
                    <td class="num">{fmt_int(r['disc'])}</td>
                    <td class="num"><strong>{fmt_int(r['pts'])}</strong></td>
                </tr>"""
            )
        return "\n".join(rows_html)

    def render_doc_mini_table(doc_list):
        out = []
        for d in doc_list:
            pq = d.get("bolsa_pq") or ""
            pq_badge = f" • PQ {esc(pq)}" if pq and pq.upper() not in ("NA", "N/A", "-") else ""
            out.append(
                f"""<tr>
                    <td><strong>{esc(d['nome'])}</strong><div class="sub">{esc(d.get('categoria',''))}{pq_badge}</div></td>
                    <td class="num">{fmt_int(d.get('total_producoes',0))}</td>
                    <td class="num">{fmt_int(d.get('artigos',0))}</td>
                    <td class="num">{fmt_int(d.get('softwares',0))}/{fmt_int(d.get('patentes',0))}</td>
                    <td class="num em">{fmt_int(d.get('prod_2025_2026',0))}</td>
                    <td class="num"><strong>{fmt_int(d.get('pontos_capes',0))}</strong></td>
                </tr>"""
            )
        return "\n".join(out)

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8" />
<title>HM·SciBI — Dossiê Técnico Executivo (UFT: BIONORTE &amp; PPGAD)</title>
<style>
  @page {{
    size: A4;
    margin: 12mm 13mm 13mm 13mm;
    @bottom-left {{
      content: "HM·SciBI • Scientific Business Intelligence (UFT — BIONORTE & PPGAD)";
      font-family: Inter, "Segoe UI", sans-serif;
      font-size: 7.5pt;
      color: #64748b;
    }}
    @bottom-right {{
      content: "Página " counter(page) " de " counter(pages);
      font-family: Inter, "Segoe UI", sans-serif;
      font-size: 7.5pt;
      font-weight: 600;
      color: #334155;
    }}
  }}
  @page :first {{
    margin-top: 9mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Inter", "Segoe UI", Roboto, Arial, sans-serif;
    color: #1e293b;
    font-size: 8.5pt;
    line-height: 1.38;
    margin: 0;
  }}
  .page-break {{ page-break-before: always; }}
  .avoid-break {{ break-inside: avoid; page-break-inside: avoid; }}

  /* Cover Hero */
  .hero {{
    background: linear-gradient(135deg, #09172a 0%, #123258 58%, #0b4f4a 100%);
    color: #ffffff;
    border-radius: 12px;
    padding: 14px 18px;
    margin-bottom: 10px;
  }}
  .hero-kicker {{
    font-size: 7.2pt;
    font-weight: 700;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: #6ee7b7;
    margin-bottom: 3px;
  }}
  .hero h1 {{
    font-size: 15.8pt;
    font-weight: 800;
    margin: 0 0 5px 0;
    line-height: 1.16;
  }}
  .hero p {{
    font-size: 8.5pt;
    color: #cbd5e1;
    margin: 0 0 8px 0;
  }}
  .hero-pills {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }}
  .hero-pill {{
    background: rgba(255,255,255,0.12);
    border: 1px solid rgba(255,255,255,0.22);
    border-radius: 99px;
    padding: 3px 10px;
    font-size: 7.6pt;
    color: #f8fafc;
  }}

  /* Section Headings */
  h2 {{
    font-size: 11.5pt;
    font-weight: 800;
    color: #0f2744;
    border-bottom: 2px solid #059669;
    padding-bottom: 4px;
    margin: 14px 0 8px 0;
    display: flex;
    align-items: center;
    gap: 6px;
  }}
  h3 {{
    font-size: 9.5pt;
    font-weight: 700;
    color: #0f2744;
    margin: 10px 0 5px 0;
  }}
  p {{ margin: 0 0 7px 0; }}

  /* KPI Grid */
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    margin-bottom: 12px;
  }}
  .kpi {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-top: 3px solid #0f2744;
    border-radius: 8px;
    padding: 8px 10px;
  }}
  .kpi.accent {{ border-top-color: #059669; background: #f0fdf4; }}
  .kpi-lbl {{ font-size: 7pt; font-weight: 700; text-transform: uppercase; color: #64748b; letter-spacing: 0.04em; }}
  .kpi-val {{ font-size: 14.5pt; font-weight: 800; color: #0f2744; margin: 2px 0; }}
  .kpi.accent .kpi-val {{ color: #047857; }}
  .kpi-sub {{ font-size: 7.2pt; color: #475569; }}

  /* Charts 2-col */
  .grid-2 {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin-bottom: 10px;
  }}
  .card {{
    border: 1px solid #e2e8f0;
    border-radius: 9px;
    padding: 9px 11px;
    background: #ffffff;
  }}
  .card-title {{
    font-size: 8.4pt;
    font-weight: 700;
    color: #0f2744;
    margin-bottom: 5px;
  }}

  /* Callout boxes */
  .callout {{
    background: #f0f9ff;
    border-left: 4px solid #0284c7;
    border-radius: 0 8px 8px 0;
    padding: 8px 12px;
    margin: 8px 0 10px 0;
    font-size: 8.3pt;
  }}
  .callout.green {{
    background: #f0fdf4;
    border-left-color: #059669;
  }}
  .callout.amber {{
    background: #fffbeb;
    border-left-color: #d97706;
  }}

  /* Tables */
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 6px 0 10px 0;
    font-size: 7.8pt;
  }}
  th {{
    background: #0f2744;
    color: #ffffff;
    font-weight: 700;
    text-align: left;
    padding: 5.5px 6px;
    font-size: 7.3pt;
    letter-spacing: 0.02em;
  }}
  td {{
    padding: 3.8px 5.5px;
    border-bottom: 1px solid #e2e8f0;
    vertical-align: top;
  }}
  tbody tr:nth-child(even) {{ background: #f8fafc; }}
  .num {{ text-align: right; white-space: nowrap; }}
  .em {{ color: #047857; font-weight: 700; }}
  .sub {{ font-size: 6.9pt; color: #64748b; }}

  .tag {{
    display: inline-block;
    padding: 1.5px 6px;
    border-radius: 99px;
    font-size: 6.8pt;
    font-weight: 700;
    white-space: nowrap;
  }}
  .tag-bio {{ background: #e0f2fe; color: #0369a1; }}
  .tag-ppgad {{ background: #dcfce7; color: #15803d; }}
  .tag-gray {{ background: #f1f5f9; color: #475569; }}
  .tag-amber {{ background: #fef3c7; color: #b45309; }}

  /* Flow Diagram */
  .flow {{
    display: grid;
    grid-template-columns: 1.15fr 0.12fr 1.05fr 0.12fr 1.05fr;
    align-items: center;
    gap: 4px;
    margin: 8px 0 12px 0;
  }}
  .flow-box {{
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 8px 9px;
    background: #f8fafc;
    font-size: 7.6pt;
  }}
  .flow-box.dark {{
    background: #0f2744;
    color: #ffffff;
    border-color: #0f2744;
  }}
  .flow-box.green {{
    background: #ecfdf5;
    border-color: #6ee7b7;
  }}
  .flow-arrow {{
    text-align: center;
    font-size: 13pt;
    font-weight: 800;
    color: #059669;
  }}

  /* Pillar cards for Roadmap */
  .pillar-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 9px;
    margin: 8px 0 10px 0;
  }}
  .pillar {{
    border: 1px solid #cbd5e1;
    border-left: 4px solid #0f2744;
    border-radius: 8px;
    padding: 8px 10px;
    background: #ffffff;
    break-inside: avoid;
  }}
  .pillar.p-green {{ border-left-color: #059669; }}
  .pillar.p-sky {{ border-left-color: #0284c7; }}
  .pillar.p-amber {{ border-left-color: #d97706; }}
  .pillar.p-purple {{ border-left-color: #7c3aed; }}
  .pillar.p-rose {{ border-left-color: #e11d48; }}
  .pillar-head {{
    font-size: 8.6pt;
    font-weight: 800;
    color: #0f2744;
    margin-bottom: 3px;
  }}
  .pillar-src {{
    font-size: 7pt;
    font-weight: 700;
    color: #059669;
    margin-bottom: 4px;
  }}
  .pillar ul {{
    margin: 0;
    padding-left: 14px;
    font-size: 7.7pt;
  }}
  .pillar li {{ margin-bottom: 2.5px; }}
</style>
</head>
<body>

<!-- ==================== PAGINA 1: CAPA & SUMARIO EXECUTIVO ==================== -->
<div class="hero">
  <div class="hero-kicker">HM·SciBI • Dossiê Técnico, Inventário de Dados &amp; Visão de Produto • 100% Gratuito (R$ 0,00)</div>
  <h1>HM·SciBI — Scientific Business Intelligence para Gestão de Pós-Graduação (UFT)</h1>
  <p>Documentação completa dos dados extraídos, janelas temporais (2021–2026), plataformas integradas, frequência de atualização e roadmap evolutivo para gestão estratégica de Programas de Pós-Graduação <em>Stricto Sensu</em>.</p>
  <div class="hero-pills">
    <span class="hero-pill"><strong>BIONORTE (Polo UFT):</strong> Coord. Prof. Dr. Horllys Gomes Barreto • {len(docs_bio_uft)} docentes</span>
    <span class="hero-pill"><strong>PPGAD Bioenergia / Agroenergia Digital (UFT):</strong> Coord. Profa. Dra. Solange Aparecida Ságio • {len(docs_ppgad_uft)} docentes</span>
    <span class="hero-pill"><strong>Emissão:</strong> {gen_str} • ETL: {etl_str}</span>
    <span class="hero-pill"><strong>Infraestrutura:</strong> Python + JavaScript + GitHub Pages &amp; Actions</span>
  </div>
</div>

<div class="kpi-grid">
  <div class="kpi">
    <div class="kpi-lbl">Produções Coordenados (UFT)</div>
    <div class="kpi-val">{fmt_int(s_uft['total'])}</div>
    <div class="kpi-sub">{fmt_int(s_uft['capes'])} CAPES (21–24) • {fmt_int(s_uft['rt'])} Tempo Real (25–26)</div>
  </div>
  <div class="kpi accent">
    <div class="kpi-lbl">Pontuação CAPES Estimada</div>
    <div class="kpi-val">{fmt_int(s_uft['pts'])} pts</div>
    <div class="kpi-sub">{fmt_dec(s_uft['pct_a1a4'], 0)}% artigos em A1–A4 • {fmt_dec(s_uft['pct_oa'], 0)}% Acesso Aberto</div>
  </div>
  <div class="kpi">
    <div class="kpi-lbl">Softwares &amp; Patentes (UFT)</div>
    <div class="kpi-val">{fmt_int(s_uft['sw'] + s_uft['pat'])}</div>
    <div class="kpi-sub">{fmt_int(s_uft['sw'])} Softwares (DEAPLI) • {fmt_int(s_uft['pat'])} Patentes</div>
  </div>
  <div class="kpi">
    <div class="kpi-lbl">Coautoria Discente / Egresso</div>
    <div class="kpi-val">{fmt_dec(s_uft['pct_disc'], 1)}%</div>
    <div class="kpi-sub">{fmt_int(s_uft['disc'])} produções c/ alunos • {len(docs_bio_uft) + len(docs_ppgad_uft)} docentes quadro 2024</div>
  </div>
</div>

<h2>1. Síntese Executiva por Coordenação Monitorada</h2>
<table>
  <thead>
    <tr>
      <th>Programa / Coordenação (UFT)</th>
      <th>Código CAPES &amp; Área</th>
      <th class="num">Nota</th>
      <th class="num">Docentes (2024)</th>
      <th class="num">Prod. 2021–24</th>
      <th class="num">2025–26*</th>
      <th class="num">Artigos</th>
      <th class="num">SW / Pat.</th>
      <th class="num">c/ Discente</th>
      <th class="num">Pts CAPES</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>PPG-BIONORTE (Polo UFT)</strong><div class="sub">Coord. Polo UFT: Prof. Dr. Horllys Gomes Barreto</div></td>
      <td>12001015038P1<div class="sub">Biotecnologia (Doutorado em Rede)</div></td>
      <td class="num"><strong>5</strong></td>
      <td class="num"><strong>{len(docs_bio_uft)}</strong> <span class="sub">/208</span></td>
      <td class="num">{fmt_int(s_bio['capes'])}</td>
      <td class="num em">{fmt_int(s_bio['rt'])}</td>
      <td class="num">{fmt_int(s_bio['art'])}</td>
      <td class="num">{s_bio['sw']} / {s_bio['pat']}</td>
      <td class="num">{fmt_dec(s_bio['pct_disc'], 1)}%</td>
      <td class="num"><strong>{fmt_int(s_bio['pts'])}</strong></td>
    </tr>
    <tr>
      <td><strong>PPGAD — Agroenergia Digital / Bioenergia</strong><div class="sub">Coord.: Profa. Dra. Solange Aparecida Ságio</div></td>
      <td>16003012005P0<div class="sub">Ciências Agrárias I (Mestrado Acadêmico)</div></td>
      <td class="num"><strong>3</strong></td>
      <td class="num"><strong>{len(docs_ppgad_uft)}</strong></td>
      <td class="num">{fmt_int(s_ppgad['capes'])}</td>
      <td class="num em">{fmt_int(s_ppgad['rt'])}</td>
      <td class="num">{fmt_int(s_ppgad['art'])}</td>
      <td class="num">{s_ppgad['sw']} / {s_ppgad['pat']}</td>
      <td class="num">{fmt_dec(s_ppgad['pct_disc'], 1)}%</td>
      <td class="num"><strong>{fmt_int(s_ppgad['pts'])}</strong></td>
    </tr>
    <tr style="background:#eef2ff; font-weight:700;">
      <td><strong>TOTAL COORDENADOS UFT (Foco Principal)</strong></td>
      <td>Polo UFT (BIONORTE + PPGAD)</td>
      <td class="num">—</td>
      <td class="num">42 vínc.</td>
      <td class="num">{fmt_int(s_uft['capes'])}</td>
      <td class="num em">{fmt_int(s_uft['rt'])}</td>
      <td class="num">{fmt_int(s_uft['art'])}</td>
      <td class="num">{s_uft['sw']} / {s_uft['pat']}</td>
      <td class="num">{fmt_dec(s_uft['pct_disc'], 1)}%</td>
      <td class="num">{fmt_int(s_uft['pts'])}</td>
    </tr>
    <tr>
      <td><strong>Base Rede Completa (Benchmarking Amazônia)</strong></td>
      <td>Todos os polos BIONORTE + PPGAD</td>
      <td class="num">—</td>
      <td class="num">235 vínc.</td>
      <td class="num">{fmt_int(s_rede['capes'])}</td>
      <td class="num em">{fmt_int(s_rede['rt'])}</td>
      <td class="num">{fmt_int(s_rede['art'])}</td>
      <td class="num">{s_rede['sw']} / {s_rede['pat']}</td>
      <td class="num">{fmt_dec(s_rede['pct_disc'], 1)}%</td>
      <td class="num">{fmt_int(s_rede['pts'])}</td>
    </tr>
  </tbody>
</table>

<div class="grid-2 avoid-break">
  <div class="card">
    <div class="card-title">Evolução Anual dos Coordenados UFT (2021–2026)</div>
    {svg_yearly}
  </div>
  <div class="card">
    <div class="card-title">Qualidade Bibliométrica — Estratos A1–A8 (Proc. 1 CAPES)</div>
    {svg_strata}
  </div>
</div>

<div class="callout green avoid-break">
  <strong>Entregáveis Já Operacionais na Versão 1.0:</strong> (1) <strong>Painel BI Web interativo</strong> com filtros cruzados, benchmarking docente vs. média e simulador de pesos CAPES; (2) <strong>Planilha Excel (.xlsx) multi-abas</strong> + <strong>CSV UTF-8 PT-BR</strong> gerados automaticamente; (3) <strong>Importador local de XML Lattes</strong> (100% no navegador, sem envio a servidores / conformidade LGPD); e (4) <strong>Pipeline automático no GitHub Actions</strong> com custo total de <strong>R$ 0,00</strong>.
</div>

<!-- ==================== PAGINA 2: INVENTARIO DE DADOS & PERIODOS ==================== -->
<div class="page-break"></div>
<h2>2. Inventário Completo: Quais Dados Foram Obtidos e de Quais Períodos</h2>
<p>Para garantir máxima fidedignidade sem custos de licenciamento, o aplicativo combina a <strong>base oficial homologada da CAPES</strong> com <strong>fontes abertas em tempo real</strong> para o biênio corrente (2025–2026). A tabela abaixo detalha cada conjunto de dados extraído:</p>

<table>
  <thead>
    <tr>
      <th style="width:19%;">Conjunto de Dados</th>
      <th style="width:13%;">Período Coberto</th>
      <th style="width:18%;">Fonte / Dataset Oficial</th>
      <th style="width:36%;">Campos &amp; Informações Extraídas</th>
      <th class="num" style="width:14%;">Volume Obtido</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>1. Programas (PPGs)</strong></td>
      <td><strong>2024</strong><div class="sub">(Ciclo 2021–2024)</div></td>
      <td>CAPES Dados Abertos<div class="sub">COLSUCUP-PROG-2024</div></td>
      <td>Código PPG, IES sede, Área de Avaliação, Nota/Conceito CAPES, Grau, Modalidade, UF.</td>
      <td class="num"><strong>2 PPGs</strong><div class="sub">BIONORTE + PPGAD</div></td>
    </tr>
    <tr>
      <td><strong>2. Quadro Docente &amp; Polos IES</strong></td>
      <td><strong>2024</strong><div class="sub">(Quadro vigente)</div></td>
      <td>CAPES Dados Abertos<div class="sub">COLSUCUP-DOCENTE-2024</div></td>
      <td>ID Pessoa, Nome, <strong>IES/Polo (ex.: UFT)</strong>, Categoria (Permanente/Colaborador/Visitante), Regime, Bolsa PQ CNPq, Ano/IES Titulação.</td>
      <td class="num"><strong>235 vínculos</strong><div class="sub">42 na UFT</div></td>
    </tr>
    <tr>
      <td><strong>3. Projetos &amp; Linhas de Pesquisa</strong></td>
      <td><strong>2024</strong><div class="sub">(Ativos no ciclo)</div></td>
      <td>CAPES Dados Abertos<div class="sub">COLSUCUP-PROJETO-2024</div></td>
      <td>Mapeamento oficial das Linhas de Pesquisa, área de concentração, quantidade e títulos de projetos vinculados.</td>
      <td class="num"><strong>579 projetos</strong><div class="sub">8 linhas oficiais</div></td>
    </tr>
    <tr>
      <td><strong>4. Produção Bibliográfica</strong></td>
      <td><strong>2021 a 2024</strong><div class="sub">(4 anos completos)</div></td>
      <td>CAPES Dados Abertos<div class="sub">PRODUCAO + DETALHE-BIB (ARTPE, LIVRO, ANAIS)</div></td>
      <td>Título, Ano, Subtipo, <strong>Linha de Pesquisa</strong>, Projeto, Periódico/Editora, ISSN/ISBN, DOI, URL, Idioma, Glosa, Vínculo com TCC.</td>
      <td class="num"><strong>5.657 obras</strong><div class="sub">1.179 na UFT</div></td>
    </tr>
    <tr>
      <td><strong>5. Softwares, Patentes &amp; PTT</strong></td>
      <td><strong>2021 a 2024</strong><div class="sub">(4 anos completos)</div></td>
      <td>CAPES Dados Abertos<div class="sub">PRODUCAO + DETALHE-TEC (DEAPLI, PATENTE, DPRODU, DESTEC, SERVTEC...)</div></td>
      <td><strong>Registros de Software (DEAPLI)</strong>, <strong>Patentes</strong>, Produtos, Processos, Relatórios e Materiais Didáticos — com código de registro/depósito, inovação, complexidade e transferência tecnológica.</td>
      <td class="num"><strong>693 itens PTT</strong><div class="sub">44 SW + 66 Pat. (rede)<br/>13 SW + 26 Pat. (UFT)</div></td>
    </tr>
    <tr>
      <td><strong>6. Autores &amp; Vínculo Discente</strong></td>
      <td><strong>2021 a 2024</strong><div class="sub">(30 arquivos CSV)</div></td>
      <td>CAPES Dados Abertos<div class="sub">PROD-AUTOR-2021A2024</div></td>
      <td>Lista completa de autores por obra, distinguindo <strong>Docentes, Discentes, Egressos, Pós-Docs e Externos</strong> — permite medir coautoria discente e isolar o Polo UFT dentro da Rede BIONORTE.</td>
      <td class="num"><strong>18.700+ vínc.</strong><div class="sub">100% cruzados</div></td>
    </tr>
    <tr>
      <td><strong>7. Publicações Tempo Real &amp; Impacto</strong></td>
      <td><strong>2025 e 2026</strong><div class="sub">(Tempo real)</div></td>
      <td>OpenAlex API + ORCID<div class="sub">39 docentes UFT + 250 ISSNs CAPES</div></td>
      <td>Artigos publicados em <strong>2025 (170)</strong> e <strong>2026 (106)</strong>, citações, Acesso Aberto, DOI, ORCID, índice <em>h</em> e <code>2yr_mean_citedness</code> dos periódicos para estimar estratos <strong>A1–A8 (Proc. 1 CAPES)</strong>.</td>
      <td class="num"><strong class="em">276 obras 25–26</strong><div class="sub">+ 250 periódicos enriquecidos</div></td>
    </tr>
    <tr>
      <td><strong>8. Complemento Local (Opcional)</strong></td>
      <td><strong>2025 e 2026</strong><div class="sub">(Sob demanda)</div></td>
      <td>XML Lattes (navegador) &amp; XML RPI/INPI</td>
      <td>Importação instantânea de softwares, patentes, livros nacionais sem DOI e anais de 2025–2026 diretamente dos currículos Lattes ou da Revista da Propriedade Industrial (Seção VII — INPI).</td>
      <td class="num"><strong>Pronto p/ uso</strong><div class="sub">Deduplicação auto</div></td>
    </tr>
  </tbody>
</table>

<div class="callout amber avoid-break">
  <strong>Fundamentação Crítica sobre 2025–2026 e Fidelidade dos Dados CAPES:</strong>
  <ul style="margin:4px 0 0 0; padding-left:16px;">
    <li><strong>Por que 2025 e 2026 ainda não constam no Portal Dados Abertos da CAPES?</strong> Em auditoria ao vivo realizada em 03/12/2026 (89 datasets publicados no portal <code>dadosabertos.capes.gov.br</code>), o ciclo consolidado mais recente da pós-graduação <em>stricto sensu</em> é <strong>2021–2024</strong> (atualizado em 12–15/12/2025). O ano-base 2025 passou por coleta excepcional/parcial automatizada (Portaria nº 14/2026, focada em vínculos) e 2026 ainda está em vigência. Por isso, a camada <strong>OpenAlex + ORCID</strong> (fonte oficial do Procedimento 1 CAPES 2025–2028) foi acoplada para entregar dados reais de 2025–2026 hoje, mantendo um detector automático que ingerirá o pacote <code>[2025 a 2028]</code> no dia em que a CAPES publicá-lo.</li>
    <li><strong>Armadilha Técnica Contornada (Truncamento de 3.000 linhas):</strong> Verificamos empiricamente que a API <code>datastore_search</code> da CAPES trunca recursos em apenas <strong>3.000 linhas</strong> (amostra de preview). Nosso ETL usa a API CKAN apenas para localizar os links oficiais mais recentes e faz <strong>leitura em streaming dos arquivos CSV integrais</strong>, assegurando <strong>100% de precisão numérica</strong>.</li>
  </ul>
</div>

<h3>Distribuição por Subtipo de Produção (Coordenados UFT — 2021 a 2026)</h3>
<div class="card avoid-break" style="padding:7px 10px;">
  <div style="display:flex; flex-wrap:wrap; gap:6px;">
    {"".join(f'<span class="tag tag-gray">{esc(st)}: <strong>{fmt_int(cnt)}</strong></span>' for st, cnt in top_subtipos)}
  </div>
</div>

<!-- ==================== PAGINA 3: LINHAS DE PESQUISA & COORDENADOS ==================== -->
<div class="page-break"></div>
<h2>3. Raio-X das Linhas de Pesquisa &amp; Pessoas Coordenadas (UFT)</h2>
<p>Visão consolidada das produções dos pesquisadores coordenados pelo <strong>Prof. Dr. Horllys Gomes Barreto</strong> (Polo UFT — Rede BIONORTE) e pela <strong>Profa. Dra. Solange Aparecida Ságio</strong> (PPGAD — Agroenergia Digital / Bioenergia), agrupadas pelas Linhas de Pesquisa oficiais registradas na CAPES:</p>

<table>
  <thead>
    <tr>
      <th style="width:14%;">Programa</th>
      <th style="width:35%;">Linha de Pesquisa (Oficial CAPES)</th>
      <th class="num">Proj.</th>
      <th class="num">Total</th>
      <th class="num">Art.</th>
      <th class="num">SW</th>
      <th class="num">Pat.</th>
      <th class="num">25–26*</th>
      <th class="num">c/ Disc.</th>
      <th class="num">Pts CAPES</th>
    </tr>
  </thead>
  <tbody>
    {render_lp_rows()}
  </tbody>
</table>

<div class="grid-2 avoid-break">
  <div class="card">
    <div class="card-title">🧬 Destaques — BIONORTE Polo UFT (Coord. Prof. Horllys)</div>
    <table style="margin:2px 0 0 0; font-size:7.3pt;">
      <thead>
        <tr>
          <th>Docente (Quadro 2024)</th>
          <th class="num">Tot.</th>
          <th class="num">Art.</th>
          <th class="num">SW/P</th>
          <th class="num">25–26</th>
          <th class="num">Pts</th>
        </tr>
      </thead>
      <tbody>
        {render_doc_mini_table(top_docs_bio)}
      </tbody>
    </table>
  </div>
  <div class="card">
    <div class="card-title">🌱 Destaques — PPGAD Bioenergia UFT (Coord. Profa. Solange)</div>
    <table style="margin:2px 0 0 0; font-size:7.3pt;">
      <thead>
        <tr>
          <th>Docente (Quadro 2024)</th>
          <th class="num">Tot.</th>
          <th class="num">Art.</th>
          <th class="num">SW/P</th>
          <th class="num">25–26</th>
          <th class="num">Pts</th>
        </tr>
      </thead>
      <tbody>
        {render_doc_mini_table(top_docs_ppgad)}
      </tbody>
    </table>
  </div>
</div>

<div class="callout avoid-break">
  <strong>Indicadores Preventivos para Reuniões de Colegiado (Detecção Automática):</strong>
  <ul style="margin:4px 0 0 0; padding-left:16px;">
    <li><strong>Cobertura de Identificação (ORCID/OpenAlex):</strong> Dos 42 vínculos docentes do quadro 2024 da UFT (39 pesquisadores únicos, pois docentes como <em>Horllys Gomes Barreto</em>, <em>Joenes Mucci Peluzio</em> e <em>Emerson Adriano Guarda</em> atuam em ambos os PPGs), <strong>{len(all_uft_docs_sorted) - len(zero_2526)} vínculos</strong> já possuem produções capturadas automaticamente em <strong>2025–2026</strong>, totalizando <strong>276 obras</strong>.</li>
    <li><strong>Alertas de Acompanhamento:</strong> <strong>{len(zero_docs)} docente</strong> do quadro 2024 (<em>{", ".join(d["nome"] for d in zero_docs) or "nenhum"}</em>) registra 0 produções na janela completa, e <strong>{len(zero_2526)} vínculos</strong> ainda não apresentam artigos indexados com DOI em 2025–2026 no OpenAlex (oportunidade para verificar atualização do ORCID nos artigos recentes ou importar o XML Lattes local para capturar livros/softwares nacionais).</li>
    <li><strong>Saneamento de Vínculo com Linha de Pesquisa:</strong> No PPGAD constam <strong>{fmt_int(lp_uft.get(("16003012005P0", "NÃO INFORMADA"), {}).get("total", 0))} produções</strong> (e <strong>{fmt_int(lp_uft.get(("12001015038P1", "NÃO INFORMADA"), {}).get("total", 0))}</strong> no BIONORTE-UFT) marcadas na CAPES com linha <em>"NÃO INFORMADA"</em> no quadriênio 2021–2024 — um ponto rápido de auditoria para melhorar a aderência linha ↔ projeto ↔ produção no ciclo 2025–2028.</li>
  </ul>
</div>

<!-- ==================== PAGINA 4: PLATAFORMAS, ARQUITETURA & FREQUENCIA ==================== -->
<div class="page-break"></div>
<h2>4. Plataformas Utilizadas, Arquitetura Gratuita e Frequência de Atualização</h2>
<p>A arquitetura foi projetada para operar com <strong>custo zero permanente (R$ 0,00)</strong>, sem dependência de servidores pagos, bancos de dados comerciais ou licenças proprietárias — utilizando exclusivamente APIs abertas oficiais e a infraestrutura gratuita do GitHub:</p>

<div class="flow avoid-break">
  <div class="flow-box">
    <strong>1. Fontes Abertas &amp; Locais</strong><br/>
    • Dados Abertos CAPES (CSV)<br/>
    • OpenAlex API + ORCID<br/>
    • RPI / INPI (XML Softwares)<br/>
    • XML Lattes (no navegador)
  </div>
  <div class="flow-arrow">→</div>
  <div class="flow-box dark">
    <strong>2. ETL Python (GitHub Actions)</strong><br/>
    • Descoberta CKAN v3<br/>
    • Streaming 1 MB (sem truncar)<br/>
    • Deduplicação DOI/Título<br/>
    • Motor de Pontuação CAPES
  </div>
  <div class="flow-arrow">→</div>
  <div class="flow-box green">
    <strong>3. Entrega BI &amp; Relatórios</strong><br/>
    • GitHub Pages (Painel BI)<br/>
    • Apache ECharts + Filtros<br/>
    • Exportação Excel (.xlsx)<br/>
    • Exportação CSV + PDF
  </div>
</div>

<table>
  <thead>
    <tr>
      <th style="width:18%;">Plataforma / Serviço</th>
      <th style="width:20%;">Papel no Aplicativo</th>
      <th style="width:19%;">Atualização na Origem</th>
      <th style="width:19%;">Atualização no App</th>
      <th style="width:24%;">Custo &amp; Limites Gratuitos</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Dados Abertos CAPES</strong><div class="sub">dadosabertos.capes.gov.br</div></td>
      <td>Espinha dorsal oficial: PPGs, Notas, Docentes, Polos, Projetos, Linhas, Produção 2021–2024, Softwares (<code>DEAPLI</code>), Patentes e Autores.</td>
      <td><strong>Anual / Quadrienal</strong><div class="sub">Após fechamento e homologação da Coleta Sucupira (último: dez/2025).</div></td>
      <td><strong>Semanal (automática)</strong><div class="sub">Detecta e ingere novos ciclos (ex.: 2025–2028) assim que publicados.</div></td>
      <td><strong>R$ 0,00</strong> — Dados públicos governamentais sem cota de download.</td>
    </tr>
    <tr>
      <td><strong>OpenAlex + ORCID</strong><div class="sub">api.openalex.org / orcid.org</div></td>
      <td>Publicações <strong>2025–2026 em tempo real</strong> (artigos nacionais c/ DOI, SciELO e internacionais), citações, Acesso Aberto e métricas de periódicos (Proc. 1 CAPES).</td>
      <td><strong>Contínua / Diária</strong><div class="sub">Novos artigos com DOI entram em poucos dias ou semanas.</div></td>
      <td><strong>Semanal (domingo)</strong><div class="sub">+ disparo manual 1 clique no GitHub Actions ou <code>atualizar_dados.bat</code>.</div></td>
      <td><strong>R$ 0,00</strong> — API Key gratuita oferece US$ 1,00/dia (~10.000 buscas/dia); consultas por DOI/ISSN são ilimitadas (US$ 0).</td>
    </tr>
    <tr>
      <td><strong>INPI — Revista RPI</strong><div class="sub">gov.br/inpi (Seção VII)</div></td>
      <td>Captura de <strong>Registros de Programa de Computador (Softwares)</strong> e Patentes de 2025–2026 via XML oficial (cruzando titular UFT e criadores).</td>
      <td><strong>Semanal</strong><div class="sub">Publicada toda terça-feira em PDF e XML estruturado.</div></td>
      <td><strong>Semanal / Sob demanda</strong><div class="sub">Conector pronto em <code>etl/inpi_client.py</code> (pasta <code>data_inpi/</code>).</div></td>
      <td><strong>R$ 0,00</strong> — Arquivos XML abertos públicos do INPI.</td>
    </tr>
    <tr>
      <td><strong>Currículo Lattes (XML)</strong><div class="sub">Importador Client-Side</div></td>
      <td>Complemento imediato de <strong>softwares, patentes, livros nacionais sem DOI e anais</strong> de 2025–2026 ainda não refletidos em bases internacionais.</td>
      <td><strong>Imediata</strong><div class="sub">Conforme o docente atualiza seu currículo no CNPq.</div></td>
      <td><strong>Instantânea (no navegador)</strong><div class="sub">Arrastar e soltar <code>.xml</code> com deduplicação automática.</div></td>
      <td><strong>R$ 0,00</strong> — Processamento 100% local na máquina do coordenador (zero risco LGPD).</td>
    </tr>
    <tr>
      <td><strong>GitHub Actions</strong><div class="sub">CI/CD em Nuvem</div></td>
      <td>Executa o ETL Python em nuvem, atualiza o JSON analítico, gera o Excel/CSV e faz commit automático no repositório.</td>
      <td>—</td>
      <td><strong>Todo domingo 06:00 UTC</strong><div class="sub">(03:00 BRT) + botão manual <em>Run workflow</em>.</div></td>
      <td><strong>R$ 0,00</strong> — Minutos ilimitados em repositórios públicos (~5 min por execução).</td>
    </tr>
    <tr>
      <td><strong>GitHub Pages</strong><div class="sub">Hospedagem Web Static</div></td>
      <td>Hospeda o Painel BI em HTML5 + Tailwind + Apache ECharts + SheetJS com HTTPS e carregamento instantâneo (zero hibernação).</td>
      <td>—</td>
      <td><strong>Contínua</strong><div class="sub">Re-publica automaticamente a cada atualização de dados.</div></td>
      <td><strong>R$ 0,00</strong> — Limite de 1 GB de site / 100 GB tráfego mensal (nosso JSON atual tem apenas 7,73 MB).</td>
    </tr>
  </tbody>
</table>

<div class="callout green avoid-break">
  <strong>Diferencial Técnico de Sustentabilidade:</strong> Ao contrário de soluções que exigem servidores pagos (AWS/Azure/Heroku) ou hibernam por inatividade (Streamlit gratuito), toda a inteligência de filtros cruzados, simulação de pesos CAPES e geração de arquivos <strong>Excel (.xlsx) / CSV</strong> roda <strong>no próprio navegador do coordenador</strong>. Isso garante velocidade instantânea, zero manutenção de servidor e disponibilidade 24/7 gratuita.
</div>

<!-- ==================== PAGINA 5: ROADMAP — O QUE MAIS PODEMOS OBTER ==================== -->
<div class="page-break"></div>
<h2>5. Evolução: O Que Mais Podemos Obter para um Aplicativo Completo de Gestão de Pós-Graduação</h2>
<p>A versão 1.0 já resolve o núcleo de <strong>produção intelectual, softwares, patentes, linhas de pesquisa e acompanhamento docente (2021–2026)</strong>. Contudo, utilizando exclusivamente <strong>outras bases abertas e gratuitas da CAPES, CNPq, INPI, SciELO e OpenAlex</strong>, é possível evoluir este projeto para uma <strong>Suíte Completa de Gestão Estratégica de PPGs</strong> (cobrindo os 3 Quesitos da Ficha de Avaliação CAPES 2025–2028):</p>

<div class="pillar-grid">
  <div class="pillar p-green">
    <div class="pillar-head">Pilar 1 — Gestão de Discentes, Orientações &amp; Egressos</div>
    <div class="pillar-src">Fontes gratuitas: CAPES Discentes + Catálogo BTD + Oasisbr/RI-UFT + ORCID</div>
    <ul>
      <li><strong>Tempo Médio de Titulação (TMT):</strong> Monitorar prazo de Mestrado (≤ 24m) e Doutorado (≤ 48m) por orientador e linha, com alerta de atrasos e risco de evasão.</li>
      <li><strong>Equilíbrio de Orientações:</strong> Identificar docentes permanentes sobrecarregados ou sem orientandos ativos (critério eliminatório na avaliação CAPES).</li>
      <li><strong>Rastreamento de Egressos:</strong> Acompanhar a produção científica dos ex-alunos até 5 anos após a titulação (peso altíssimo no Quesito 2 — Formação).</li>
      <li><strong>Vínculo Dissertação/Tese ↔ Artigo:</strong> Medir quantas defesas geraram publicações ou softwares registrados.</li>
    </ul>
  </div>

  <div class="pillar p-sky">
    <div class="pillar-head">Pilar 2 — Fomento, Bolsas &amp; Captação de Recursos</div>
    <div class="pillar-src">Fontes gratuitas: CAPES Financiadores + DPB/PROAP/PROEX (2022–2025) + DRI</div>
    <ul>
      <li><strong>Mapa de Financiamento por Projeto:</strong> Cruzar os datasets <code>FINANCIADOR</code> e <code>PROJETO</code> da CAPES para ver captação por linha (CNPq, CAPES, FINEP, FAPT-TO, empresas).</li>
      <li><strong>Gestão de Bolsas CAPES (já disponível até 2025!):</strong> Integrar os datasets <code>2022-a-2025-concessao-de-bolsas</code> e <code>PROAP/PROEX</code> (já publicados pela CAPES até 2025!) para acompanhar cotas e custeio.</li>
      <li><strong>Retorno por Fomento:</strong> Relacionar recursos captados com produção qualificada e inovação tecnológica.</li>
    </ul>
  </div>

  <div class="pillar p-amber">
    <div class="pillar-head">Pilar 3 — Automação Total de Softwares &amp; Patentes (2026)</div>
    <div class="pillar-src">Fontes gratuitas: Crawler Semanal XML RPI/INPI + GitHub/Zenodo DOIs</div>
    <ul>
      <li><strong>Robô Semanal do INPI (toda terça-feira):</strong> Baixar automaticamente o XML da Seção VII (Programas de Computador) e Patentes da RPI/INPI, filtrando pelo CNPJ/nome da UFT e pelos criadores do PPG.</li>
      <li><strong>Certificados Automáticos:</strong> Registrar automaticamente o número do processo, despacho (cód. 730 — expedição de certificado) e data sem depender de envio manual.</li>
      <li><strong>Integração Software Livre (GitHub/Zenodo):</strong> Capturar repositórios científicos com DOI/DataCite desenvolvidos na linha de <em>Agroenergia Digital</em>.</li>
    </ul>
  </div>

  <div class="pillar p-purple">
    <div class="pillar-head">Pilar 4 — Simulador de Nota CAPES 2025–2028 (Por Área)</div>
    <div class="pillar-src">Fontes gratuitas: Documentos de Área CAPES + OpenAlex FWCI &amp; Países</div>
    <ul>
      <li><strong>Regras Exatas das Áreas:</strong> Pré-carregar perfis oficiais de <em>Biotecnologia</em> (BIONORTE) e <em>Ciências Agrárias I</em> (PPGAD), calculando <strong>I-Geral, I-Restrito e DP (Docente Permanente)</strong>.</li>
      <li><strong>Simulador "O que falta para subir de nota?":</strong> Projeção prática de metas para elevar o PPGAD (Nota 3 → 4) e o BIONORTE (Nota 5 → 6).</li>
      <li><strong>Internacionalização &amp; Procedimentos 2 e 3:</strong> Medir % de artigos com coautores estrangeiros (via <code>authorships.countries</code> do OpenAlex), <strong>FWCI</strong> (impacto normalizado por área) e sugerir automaticamente os <em>"Produtos Destaques"</em> do quadriênio.</li>
    </ul>
  </div>

  <div class="pillar p-rose">
    <div class="pillar-head">Pilar 5 — Benchmarking Nacional &amp; Grafos de Colaboração</div>
    <div class="pillar-src">Fontes gratuitas: CAPES Nacional (todos PPGs da Área) + OpenAlex</div>
    <ul>
      <li><strong>Benchmarking contra Pares Nacionais:</strong> Comparar o PPGAD com a mediana dos PPGs Nota 3, 4 e 5 de <em>Ciências Agrárias I</em> no Brasil, e o Polo UFT contra todos os polos amazônicos da Rede BIONORTE (UFPA, UFAM, UFMA, UFAC...).</li>
      <li><strong>Grafo de Coautorias (Rede Interna):</strong> Visualizar interativamente quem publica com quem entre linhas de pesquisa, detectando docentes isolados ou oportunidades de sinergia entre BIONORTE e PPGAD.</li>
    </ul>
  </div>

  <div class="pillar">
    <div class="pillar-head">Pilar 6 — Assistente Operacional do Coordenador &amp; Pré-Sucupira</div>
    <div class="pillar-src">Fontes gratuitas: GitHub Actions + Alertas E-mail/Telegram + Validador</div>
    <ul>
      <li><strong>Auditoria Pré-Coleta Sucupira:</strong> Lista automática de pendências (obras sem linha de pesquisa, ausência de coautoria discente, docentes sem produção no ano, possíveis duplicidades ou periódicos suspeitos).</li>
      <li><strong>Alertas Inteligentes Mensais:</strong> Envio automático de boletim resumido por e-mail ou Telegram aos coordenadores sempre que surgir nova publicação ou registro de software.</li>
      <li><strong>Relatório de Autoavaliação em 1 Clique:</strong> Geração automatizada de caderno PDF/Word para a PROPESQ/UFT e reuniões de colegiado.</li>
    </ul>
  </div>
</div>

<!-- ==================== PAGINA 6: ROADMAP DE EXECUCAO & CONCLUSAO ==================== -->
<div class="page-break"></div>
<h2>6. Roadmap Sugerido de Evolução (Mantendo Custo Zero no GitHub)</h2>
<p>A evolução do aplicativo pode ser feita em ciclos incrementais curtos, preservando 100% da arquitetura gratuita no GitHub e validando cada entrega diretamente com as coordenações:</p>

<table>
  <thead>
    <tr>
      <th style="width:14%;">Versão</th>
      <th style="width:28%;">Módulos &amp; Entregas Principais</th>
      <th style="width:28%;">Novas Fontes Gratuitas Integradas</th>
      <th style="width:18%;">Impacto na Gestão</th>
      <th class="num" style="width:12%;">Custo</th>
    </tr>
  </thead>
  <tbody>
    <tr style="background:#f0fdf4;">
      <td><strong>v1.0 (Entregue)</strong><div class="sub">✅ 100% pronta</div></td>
      <td>Painel BI (BIONORTE-UFT + PPGAD), Linhas de Pesquisa, Pessoas Coordenadas, Softwares/Patentes, 2025–2026 Tempo Real, Simulador de Pesos, Excel/CSV, Importador Lattes XML e GitHub Actions.</td>
      <td>CAPES (Prog, Docentes, Projetos, Produção, Autores, Detalhes) + OpenAlex/ORCID + Lattes Local.</td>
      <td>Visibilidade imediata 2021–2026 e relatórios gerenciais em 1 clique.</td>
      <td class="num em">R$ 0,00</td>
    </tr>
    <tr>
      <td><strong>v1.5 (Curto Prazo)</strong><div class="sub">1–2 semanas</div></td>
      <td>Módulo de <strong>Discentes, Orientações e Tempo de Titulação</strong> + <strong>Crawler automático semanal da RPI/INPI</strong> (softwares/patentes 2025–2026) + Exportação de fichas individuais por docente em PDF.</td>
      <td>CAPES Discentes + Catálogo BTD + XML Semanal INPI (Seção VII).</td>
      <td>Controle completo de prazos de defesa, egressos e registros INPI automáticos.</td>
      <td class="num em">R$ 0,00</td>
    </tr>
    <tr>
      <td><strong>v2.0 (Médio Prazo)</strong><div class="sub">2–4 semanas</div></td>
      <td><strong>Simulador de Nota CAPES 2025–2028</strong> (regras de <em>Biotecnologia</em> e <em>Ciências Agrárias I</em>) + <strong>Fomento &amp; Bolsas PROAP/DS</strong> + <strong>Internacionalização &amp; FWCI</strong> (Proc. 2) + <strong>Grafo de Coautorias</strong>.</td>
      <td>CAPES Financiadores + DPB Bolsas (até 2025) + OpenAlex FWCI/Países + Oasisbr/RI-UFT.</td>
      <td>Planejamento estratégico real de elevação de nota (3→4 e 5→6).</td>
      <td class="num em">R$ 0,00</td>
    </tr>
    <tr>
      <td><strong>v3.0 (Institucional UFT)</strong><div class="sub">Expansão PROPESQ</div></td>
      <td>Expansão para <strong>todos os PPGs da UFT</strong> (bastando adicionar os códigos no <code>config/programs.json</code>) + <strong>Benchmarking Nacional por Área</strong> + <strong>Auditoria Pré-Sucupira</strong> + Alertas mensais.</td>
      <td>Base CAPES por Área de Avaliação + Notificações via GitHub Actions.</td>
      <td>Plataforma institucional aberta da UFT substituindo licenças pagas.</td>
      <td class="num em">R$ 0,00</td>
    </tr>
  </tbody>
</table>

<h2>7. Como Colocar em Produção Gratuita no GitHub (Resumo Operacional)</h2>
<div class="grid-2 avoid-break">
  <div class="card">
    <div class="card-title">Passo a Passo (3 Minutos — Sem Instalar Node.js)</div>
    <ol style="margin:4px 0 0 0; padding-left:16px; font-size:8pt;">
      <li>Criar um repositório público gratuito no GitHub (ex.: <code>ppg-bi-capes-uft</code>) e enviar os arquivos da pasta <code>ppg-bi-capes/</code>.</li>
      <li>Acessar <strong>Settings → Pages</strong>, escolher Branch <code>main</code> e pasta <code>/docs</code> → clicar em <strong>Save</strong>.</li>
      <li><em>(Recomendado)</em> Criar chave gratuita no <strong>OpenAlex</strong> (US$ 1/dia sem cartão) e salvar em <strong>Settings → Secrets → Actions</strong> como <code>OPENALEX_API_KEY</code>.</li>
      <li>Ativar a aba <strong>Actions</strong>: todo domingo o robô atualizará os dados automaticamente e publicará o painel atualizado.</li>
    </ol>
  </div>
  <div class="card">
    <div class="card-title">Uso Local Imediato no Windows (Já Configurado)</div>
    <ul style="margin:4px 0 0 0; padding-left:16px; font-size:8pt;">
      <li><strong>Abrir o Painel BI:</strong> Clique duas vezes em <code>iniciar_painel.bat</code> (abre <code>http://127.0.0.1:8899</code>).</li>
      <li><strong>Atualizar Dados CAPES + OpenAlex:</strong> Clique duas vezes em <code>atualizar_dados.bat</code>.</li>
      <li><strong>Relatórios Prontos:</strong> Sempre salvos na pasta <code>exports/</code> (<code>relatorio_ppg_capes.xlsx</code>, <code>producoes_capes.csv</code> e este Dossiê PDF).</li>
      <li><strong>Expandir para outros PPGs:</strong> Basta incluir novos códigos CAPES em <code>config/programs.json</code>.</li>
    </ul>
  </div>
</div>

<div class="callout green avoid-break" style="margin-top:12px;">
  <strong>Conclusão Executiva:</strong> O protótipo funcional entregue já comprova a viabilidade integral de construir uma plataforma de inteligência acadêmica de nível comercial (<em>benchmarking StelaTek</em>) a <strong>custo zero</strong>, combinando transparência metodológica (CAPES Oficial 2021–2024 + OpenAlex Tempo Real 2025–2026 + INPI/Lattes) e autonomia total para os coordenadores do <strong>PPG-BIONORTE (Polo UFT)</strong> e do <strong>PPGAD (UFT)</strong>.
</div>

</body>
</html>
"""


def main() -> None:
    with open(DATA_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)

    html_content = build_html(data)
    os.makedirs(os.path.dirname(OUT_PDF), exist_ok=True)
    os.makedirs(os.path.dirname(DOCS_PDF), exist_ok=True)

    browser = find_browser()
    with tempfile.NamedTemporaryFile("w", suffix=".html", encoding="utf-8", delete=False) as tmp:
        tmp.write(html_content)
        tmp_html = tmp.name

    try:
        file_url = "file:///" + tmp_html.replace("\\", "/")
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-pdf-header-footer",
            "--run-all-compositor-stages-before-draw",
            f"--print-to-pdf={OUT_PDF}",
            file_url,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode != 0 or not os.path.exists(OUT_PDF):
            raise RuntimeError(f"Erro ao gerar PDF via {browser}: {res.stderr}")

        shutil.copy2(OUT_PDF, DOCS_PDF)
        size_kb = os.path.getsize(OUT_PDF) / 1024
        print(f"PDF gerado com sucesso: {OUT_PDF} ({size_kb:.1f} KB)")
        print(f"Copia web disponivel em: {DOCS_PDF}")
    finally:
        if os.path.exists(tmp_html):
            os.remove(tmp_html)


if __name__ == "__main__":
    main()
