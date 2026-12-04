import { exportFilteredCsv, exportFilteredExcel } from "./export.js";
import { deduplicateIncoming, enrichRecordsWithOpenAlexIssn, parseLattesFile } from "./lattes_parser.js";

const LATTES_STORAGE_KEY = "hm_scibi_lattes_local_v15";

const state = {
  raw: null,
  producoes: [],
  weights: {},
  activeTab: "visao-geral",
  preset: "coordenados-uft",
  filters: {
    programa: "ALL",
    polo: "UFT",
    linha: "ALL",
    docente: "ALL",
    periodo: "ALL",
    subtipo: "ALL",
    fonte: "ALL",
    busca: "",
    onlyLinhasFoco: false,
    onlyDocentesFoco: false,
  },
  page: 1,
  pageSize: 25,
  charts: {},
  docenteSort: { key: "pontos", dir: "desc" },
};

const WEIGHT_LABELS = {
  A1: "Artigo Estrato A1",
  A2: "Artigo Estrato A2",
  A3: "Artigo Estrato A3",
  A4: "Artigo Estrato A4",
  A5: "Artigo Estrato A5",
  A6: "Artigo Estrato A6",
  A7: "Artigo Estrato A7",
  A8: "Artigo Estrato A8",
  ARTIGO_SEM_ESTRATO: "Artigo s/ Estrato (NC)",
  SOFTWARE_REGISTRADO: "Software c/ Registro INPI",
  SOFTWARE_SEM_REGISTRO: "Software s/ Registro",
  PATENTE: "Patente Depositada/Concedida",
  LIVRO: "Livro / Capítulo",
  ANAIS: "Trabalho em Anais",
  TECNICA_OUTRA: "Outra Produção Técnica (PTT)",
  BONUS_COAUTORIA_DISCENTE: "Bônus Coautoria Discente/Egresso",
};

function computeScore(rec, w) {
  if (rec.glosa) return 0;
  const sub = (rec.subtipo || "").toUpperCase();
  const tipo = (rec.tipo || "").toUpperCase();
  const est = (rec.estrato || "").toUpperCase();
  let base = 0;

  if (sub.includes("ARTIGO")) {
    base = w[est] !== undefined ? Number(w[est]) : Number(w.ARTIGO_SEM_ESTRATO ?? 15);
  } else if (rec.is_software || sub.includes("APLICATIVO") || sub.includes("SOFTWARE")) {
    base = rec.registro_software || rec.codigo_registro
      ? Number(w.SOFTWARE_REGISTRADO ?? 70)
      : Number(w.SOFTWARE_SEM_REGISTRO ?? 35);
  } else if (rec.is_patente || sub.includes("PATENTE")) {
    base = Number(w.PATENTE ?? 90);
  } else if (sub.includes("LIVRO")) {
    base = Number(w.LIVRO ?? 60);
  } else if (sub.includes("ANAIS")) {
    base = Number(w.ANAIS ?? 15);
  } else if (tipo.includes("TÉCNICA") || tipo.includes("TECNICA")) {
    base = Number(w.TECNICA_OUTRA ?? 25);
  } else {
    base = Number(w.ARTISTICA ?? 20);
  }

  if (rec.tem_discente_ou_egresso) {
    base += Number(w.BONUS_COAUTORIA_DISCENTE ?? 10);
  }
  return Math.round(base * 100) / 100;
}

function recalcAllScores() {
  for (const r of state.producoes) {
    r.pontos_capes = computeScore(r, state.weights);
  }
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtNum(n, dec = 0) {
  return Number(n || 0).toLocaleString("pt-BR", {
    minimumFractionDigits: dec,
    maximumFractionDigits: dec,
  });
}

function getSourceBadge(fonte) {
  if (fonte === "CAPES_OFICIAL") return `<span class="badge badge-capes">CAPES Oficial</span>`;
  if (fonte === "OPENALEX_TEMPO_REAL") return `<span class="badge badge-oa">OpenAlex 2025–26</span>`;
  if (fonte === "LATTES_XML_LOCAL" || fonte === "LATTES_HTML_LOCAL") return `<span class="badge badge-lattes">Lattes Local</span>`;
  if (fonte === "INPI_RPI") return `<span class="badge badge-inpi">INPI RPI</span>`;
  return `<span class="badge badge-capes">${esc(fonte)}</span>`;
}

function getFilteredRecords() {
  const f = state.filters;
  const q = (f.busca || "").trim().toLowerCase();

  return state.producoes.filter((r) => {
    if (f.onlyLinhasFoco && !r.is_linha_foco) return false;
    if (f.onlyDocentesFoco && !r.is_docente_foco) return false;
    if (f.programa !== "ALL" && r.cd_programa !== f.programa) return false;
    if (f.polo !== "ALL" && !(r.polos_ies || []).includes(f.polo)) return false;
    if (f.linha !== "ALL" && r.linha_pesquisa !== f.linha) return false;
    if (f.docente !== "ALL" && !(r.docentes || []).includes(f.docente)) return false;
    if (f.fonte !== "ALL" && r.fonte !== f.fonte) return false;

    if (f.periodo !== "ALL") {
      const y = Number(r.ano);
      if (f.periodo === "2025-2026" && y < 2025) return false;
      else if (f.periodo === "2021-2024" && (y < 2021 || y > 2024)) return false;
      else if (/^\d{4}$/.test(f.periodo) && y !== Number(f.periodo)) return false;
    }

    if (f.subtipo !== "ALL") {
      const sub = (r.subtipo || "").toUpperCase();
      if (f.subtipo === "ARTIGO" && !sub.includes("ARTIGO")) return false;
      if (f.subtipo === "SOFTWARE" && !r.is_software) return false;
      if (f.subtipo === "PATENTE" && !r.is_patente) return false;
      if (f.subtipo === "PTT_SW_PAT" && !(r.is_software || r.is_patente)) return false;
      if (f.subtipo === "LIVRO" && !sub.includes("LIVRO")) return false;
      if (f.subtipo === "ANAIS" && !sub.includes("ANAIS")) return false;
      if (f.subtipo === "TECNICA_GERAL" && !(r.tipo || "").toUpperCase().includes("TÉCNICA")) return false;
    }

    if (q) {
      const hay = [
        r.titulo,
        r.veiculo,
        r.linha_pesquisa,
        r.projeto,
        r.doi,
        r.codigo_registro,
        (r.docentes || []).join(" "),
        (r.autores || []).join(" "),
      ]
        .join(" ")
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }

    return true;
  });
}

function aggregateByLine(records) {
  const map = new Map();
  const projCountMap = new Map();
  for (const lp of state.raw?.linhas_pesquisa || []) {
    projCountMap.set(`${lp.cd_programa}|${lp.linha_pesquisa}`, lp.qtd_projetos || 0);
  }

  for (const r of records) {
    const key = `${r.cd_programa}|${r.linha_pesquisa}`;
    if (!map.has(key)) {
      map.set(key, {
        cd_programa: r.cd_programa,
        programa_short: r.programa_short,
        linha_pesquisa: r.linha_pesquisa,
        is_linha_foco: r.is_linha_foco,
        qtd_projetos: projCountMap.get(key) || 0,
        total: 0,
        artigos: 0,
        softwares: 0,
        patentes: 0,
        livros: 0,
        rt2526: 0,
        comDiscente: 0,
        pontos: 0,
      });
    }
    const b = map.get(key);
    b.total += 1;
    if ((r.subtipo || "").toUpperCase().includes("ARTIGO")) b.artigos += 1;
    if (r.is_software) b.softwares += 1;
    if (r.is_patente) b.patentes += 1;
    if ((r.subtipo || "").toUpperCase().includes("LIVRO")) b.livros += 1;
    if (Number(r.ano) >= 2025) b.rt2526 += 1;
    if (r.tem_discente_ou_egresso) b.comDiscente += 1;
    b.pontos += Number(r.pontos_capes || 0);
  }
  return Array.from(map.values()).sort((a, b) => b.pontos - a.pontos || b.total - a.total);
}

function aggregateByDocente(records) {
  const f = state.filters;
  const docMeta = new Map();
  const map = new Map();

  // Pre-semeia TODOS os docentes oficiais do recorte (Programa / Polo / Linha / Docente)
  // para que o coordenador tambem visualize docentes com 0 producoes no periodo filtrado!
  for (const d of state.raw?.docentes || []) {
    const key = `${d.cd_programa}|${d.nome}`;
    docMeta.set(key, d);

    if (f.programa !== "ALL" && d.cd_programa !== f.programa) continue;
    if (f.polo !== "ALL" && (d.ies_polo || "").toUpperCase() !== f.polo.toUpperCase()) continue;
    if (f.docente !== "ALL" && d.nome !== f.docente) continue;
    if (f.linha !== "ALL" && !(d.linhas_pesquisa || []).includes(f.linha)) continue;

    map.set(key, {
      nome: d.nome,
      cd_programa: d.cd_programa,
      programa_short: d.programa_short,
      ies_polo: d.ies_polo || "",
      categoria: d.categoria || "DOCENTE",
      bolsa_pq: d.bolsa_pq || "",
      orcid: d.orcid || "",
      citacoes_openalex: d.citacoes_openalex || 0,
      is_foco: Boolean(d.is_foco),
      linhasSet: new Set(d.linhas_pesquisa || []),
      total: 0,
      artigos: 0,
      softwares: 0,
      patentes: 0,
      rt2526: 0,
      pontos: 0,
    });
  }

  for (const r of records) {
    for (const nome of r.docentes || []) {
      const key = `${r.cd_programa}|${nome}`;
      if (!map.has(key)) {
        const meta = docMeta.get(key) || {};
        map.set(key, {
          nome,
          cd_programa: r.cd_programa,
          programa_short: r.programa_short,
          ies_polo: meta.ies_polo || (r.polos_ies || [])[0] || "",
          categoria: meta.categoria || "DOCENTE",
          bolsa_pq: meta.bolsa_pq || "",
          orcid: meta.orcid || "",
          citacoes_openalex: meta.citacoes_openalex || 0,
          is_foco: Boolean(meta.is_foco || nome.includes("HORLLYS") || nome.includes("SOLANGE")),
          linhasSet: new Set(),
          total: 0,
          artigos: 0,
          softwares: 0,
          patentes: 0,
          rt2526: 0,
          pontos: 0,
        });
      }
      const d = map.get(key);
      if (r.linha_pesquisa && r.linha_pesquisa !== "NÃO INFORMADA") d.linhasSet.add(r.linha_pesquisa);
      d.total += 1;
      if ((r.subtipo || "").toUpperCase().includes("ARTIGO")) d.artigos += 1;
      if (r.is_software) d.softwares += 1;
      if (r.is_patente) d.patentes += 1;
      if (Number(r.ano) >= 2025) d.rt2526 += 1;
      d.pontos += Number(r.pontos_capes || 0);
    }
  }

  const list = Array.from(map.values()).map((d) => ({
    ...d,
    linhas: Array.from(d.linhasSet),
  }));

  const avgPts = list.length ? list.reduce((s, d) => s + d.pontos, 0) / list.length : 0;
  for (const d of list) {
    d.mediaRecorte = avgPts;
    if (d.total === 0) d.statusMedia = "Sem produção no período";
    else if (d.pontos >= avgPts * 1.15) d.statusMedia = "Acima da Média";
    else if (d.pontos >= avgPts * 0.85) d.statusMedia = "Na Média";
    else d.statusMedia = "Abaixo da Média";
  }

  const { key, dir } = state.docenteSort;
  list.sort((a, b) => {
    const va = a[key] ?? 0;
    const vb = b[key] ?? 0;
    if (typeof va === "string") return dir === "asc" ? va.localeCompare(vb) : vb.localeCompare(va);
    return dir === "asc" ? va - vb : vb - va;
  });

  return { list, avgPts };
}

function getActiveFiltersDescription() {
  const parts = [];
  const f = state.filters;
  if (f.onlyLinhasFoco) parts.push("Linhas Foco (Horllys & Solange)");
  if (f.onlyDocentesFoco) parts.push("Somente Horllys & Solange");
  if (f.programa !== "ALL") {
    const p = state.raw?.programs?.find((x) => x.code === f.programa);
    parts.push(`PPG: ${p?.short_name || f.programa}`);
  }
  if (f.polo !== "ALL") parts.push(`Polo: ${f.polo}`);
  if (f.linha !== "ALL") parts.push(`Linha: ${f.linha}`);
  if (f.docente !== "ALL") parts.push(`Docente: ${f.docente}`);
  if (f.periodo !== "ALL") parts.push(`Período: ${f.periodo}`);
  if (f.subtipo !== "ALL") parts.push(`Tipo: ${f.subtipo}`);
  if (f.fonte !== "ALL") parts.push(`Fonte: ${f.fonte}`);
  if (f.busca) parts.push(`Busca: "${f.busca}"`);
  return parts.length ? parts.join(" • ") : "Base Completa (Todos os PPGs e Linhas)";
}

function populateSelectOptions() {
  const raw = state.raw;
  const selProg = document.getElementById("filter-programa");
  selProg.innerHTML =
    `<option value="ALL">Todos os Programas (BIONORTE + PPGAD)</option>` +
    raw.programs
      .map(
        (p) =>
          `<option value="${esc(p.code)}">${esc(p.short_name)} (Nota ${esc(p.nota_capes)} — ${esc(p.area_avaliacao)})</option>`
      )
      .join("");

  const polos = Array.from(new Set(state.producoes.flatMap((r) => r.polos_ies || []).filter(Boolean))).sort();
  const selPolo = document.getElementById("filter-polo");
  selPolo.innerHTML =
    `<option value="ALL">Todos os Polos / IES</option>` +
    polos.map((p) => `<option value="${esc(p)}">${esc(p)}${p === "UFT" ? " ⭐ (Foco)" : ""}</option>`).join("");

  refreshDependentSelects();

  // Popula selects do modal Lattes
  const latProg = document.getElementById("lattes-programa");
  latProg.innerHTML = raw.programs
    .map((p) => `<option value="${esc(p.code)}">${esc(p.short_name)}</option>`)
    .join("");
  updateLattesLinesSelect();
}

function updateLattesLinesSelect() {
  const cd = document.getElementById("lattes-programa").value;
  const lines = Array.from(
    new Set(
      state.producoes
        .filter((r) => r.cd_programa === cd && r.linha_pesquisa !== "NÃO INFORMADA")
        .map((r) => r.linha_pesquisa)
    )
  ).sort();
  document.getElementById("lattes-linha").innerHTML = lines
    .map((l) => `<option value="${esc(l)}">${esc(l)}</option>`)
    .join("");
}

function refreshDependentSelects() {
  const f = state.filters;
  const subsetForLists = state.producoes.filter((r) => {
    if (f.programa !== "ALL" && r.cd_programa !== f.programa) return false;
    if (f.polo !== "ALL" && !(r.polos_ies || []).includes(f.polo)) return false;
    return true;
  });

  // Linhas
  const lineMeta = new Map();
  for (const r of subsetForLists) {
    if (!lineMeta.has(r.linha_pesquisa)) lineMeta.set(r.linha_pesquisa, r.is_linha_foco);
    else if (r.is_linha_foco) lineMeta.set(r.linha_pesquisa, true);
  }
  const lines = Array.from(lineMeta.entries()).sort((a, b) => Number(b[1]) - Number(a[1]) || a[0].localeCompare(b[0]));
  const selLinha = document.getElementById("filter-linha");
  const prevLinha = f.linha;
  selLinha.innerHTML =
    `<option value="ALL">Todas as Linhas de Pesquisa (${lines.length})</option>` +
    lines
      .map(([lp, isF]) => `<option value="${esc(lp)}">${isF ? "⭐ " : ""}${esc(lp)}</option>`)
      .join("");
  selLinha.value = lines.some(([lp]) => lp === prevLinha) ? prevLinha : "ALL";
  f.linha = selLinha.value;

  // Docentes
  const docSet = new Set();
  for (const r of subsetForLists) {
    if (f.linha !== "ALL" && r.linha_pesquisa !== f.linha) continue;
    for (const d of r.docentes || []) docSet.add(d);
  }
  const docs = Array.from(docSet).sort((a, b) => {
    const af = a.includes("HORLLYS") || a.includes("SOLANGE") ? 0 : 1;
    const bf = b.includes("HORLLYS") || b.includes("SOLANGE") ? 0 : 1;
    return af - bf || a.localeCompare(b);
  });
  const selDoc = document.getElementById("filter-docente");
  const prevDoc = f.docente;
  selDoc.innerHTML =
    `<option value="ALL">Todos os Docentes (${docs.length})</option>` +
    docs
      .map((d) => {
        const star = d.includes("HORLLYS") || d.includes("SOLANGE") ? "⭐ " : "";
        return `<option value="${esc(d)}">${star}${esc(d)}</option>`;
      })
      .join("");
  selDoc.value = docs.includes(prevDoc) ? prevDoc : "ALL";
  f.docente = selDoc.value;
}

function applyPreset(presetName) {
  state.preset = presetName;
  state.page = 1;
  const f = state.filters;

  // Reset base
  f.programa = "ALL";
  f.polo = "ALL";
  f.linha = "ALL";
  f.docente = "ALL";
  f.periodo = "ALL";
  f.subtipo = "ALL";
  f.fonte = "ALL";
  f.onlyLinhasFoco = false;
  f.onlyDocentesFoco = false;

  if (presetName === "coordenados-uft") {
    f.polo = "UFT";
  } else if (presetName === "coord-horllys") {
    f.programa = "12001015038P1";
    f.polo = "UFT";
  } else if (presetName === "coord-solange") {
    f.programa = "16003012005P0";
    f.polo = "UFT";
  } else if (presetName === "tempo-real-uft") {
    f.polo = "UFT";
    f.periodo = "2025-2026";
  } else if (presetName === "softwares-patentes-uft") {
    f.polo = "UFT";
    f.subtipo = "PTT_SW_PAT";
  } else if (presetName === "todos") {
    // toda a rede para benchmarking
  }

  syncControlsFromState();
  refreshDependentSelects();
  renderAll();
}

function syncControlsFromState() {
  const f = state.filters;
  document.getElementById("filter-programa").value = f.programa;
  document.getElementById("filter-polo").value = f.polo;
  document.getElementById("filter-periodo").value = f.periodo;
  document.getElementById("filter-subtipo").value = f.subtipo;
  document.getElementById("filter-fonte").value = f.fonte;
  document.getElementById("filter-busca").value = f.busca;

  document.querySelectorAll(".preset-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.preset === state.preset);
  });
}

function ensureChart(id) {
  const dom = document.getElementById(id);
  if (!dom || typeof window.echarts === "undefined") return null;
  if (!state.charts[id]) {
    state.charts[id] = window.echarts.init(dom);
  }
  return state.charts[id];
}

function renderKPIs(records, linhasResumo, docentesResumo) {
  const totalPts = records.reduce((s, r) => s + (r.pontos_capes || 0), 0);
  const artigos = records.filter((r) => (r.subtipo || "").toUpperCase().includes("ARTIGO"));
  const oaArtigos = artigos.filter((r) => r.acesso_aberto).length;
  const softwares = records.filter((r) => r.is_software);
  const swReg = softwares.filter((s) => s.registro_software).length;
  const patentes = records.filter((r) => r.is_patente);
  const rt2526 = records.filter((r) => Number(r.ano) >= 2025);
  const comDisc = records.filter((r) => r.tem_discente_ou_egresso).length;
  const a1a4 = artigos.filter((r) => ["A1", "A2", "A3", "A4"].includes(r.estrato)).length;

  document.getElementById("kpi-total").textContent = fmtNum(records.length);
  document.getElementById("kpi-total-sub").textContent =
    `${fmtNum(records.length - rt2526.length)} CAPES (21–24) • ${fmtNum(rt2526.length)} Tempo Real (25–26)`;

  document.getElementById("kpi-pontos").textContent = fmtNum(totalPts, 0);
  const avgDoc = docentesResumo.length ? totalPts / docentesResumo.length : 0;
  document.getElementById("kpi-pontos-sub").textContent =
    `Média ${fmtNum(avgDoc, 1)} pts/docente • ${artigos.length ? Math.round((a1a4 / artigos.length) * 100) : 0}% art. A1–A4`;

  document.getElementById("kpi-artigos").textContent = fmtNum(artigos.length);
  document.getElementById("kpi-artigos-sub").textContent =
    `${artigos.length ? Math.round((oaArtigos / artigos.length) * 100) : 0}% Acesso Aberto • ${fmtNum(records.reduce((s, r) => s + (r.citacoes || 0), 0))} citações`;

  document.getElementById("kpi-ptt").textContent = fmtNum(softwares.length + patentes.length);
  document.getElementById("kpi-ptt-sub").textContent =
    `${fmtNum(softwares.length)} Softwares (${swReg} reg.) • ${fmtNum(patentes.length)} Patentes`;

  const pctDisc = records.length ? (comDisc / records.length) * 100 : 0;
  document.getElementById("kpi-discente").textContent = `${fmtNum(pctDisc, 1)}%`;
  document.getElementById("kpi-discente-sub").textContent = `${fmtNum(comDisc)} produções com discente/egresso`;

  document.getElementById("kpi-linhas").textContent = `${linhasResumo.length} / ${docentesResumo.length}`;
  document.getElementById("kpi-linhas-sub").textContent = `Linhas de pesquisa / docentes no recorte`;

  document.getElementById("active-filter-summary").textContent = getActiveFiltersDescription();
}

function renderCharts(records, linhasResumo, docentesResumo, avgDocPts) {
  // 1. Evolucao Anual (2021-2026)
  const cTimeline = ensureChart("chart-timeline");
  if (cTimeline) {
    const years = [2021, 2022, 2023, 2024, 2025, 2026];
    const artY = years.map((y) => records.filter((r) => r.ano === y && (r.subtipo || "").toUpperCase().includes("ARTIGO")).length);
    const pttY = years.map((y) => records.filter((r) => r.ano === y && (r.is_software || r.is_patente)).length);
    const livY = years.map((y) => records.filter((r) => r.ano === y && (r.subtipo || "").toUpperCase().includes("LIVRO")).length);
    const outY = years.map((y) =>
      records.filter(
        (r) =>
          r.ano === y &&
          !(r.subtipo || "").toUpperCase().includes("ARTIGO") &&
          !r.is_software &&
          !r.is_patente &&
          !(r.subtipo || "").toUpperCase().includes("LIVRO")
      ).length
    );
    const ptsY = years.map((y) =>
      Math.round(records.filter((r) => r.ano === y).reduce((s, r) => s + (r.pontos_capes || 0), 0))
    );

    cTimeline.setOption({
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: { bottom: 0, itemWidth: 12, itemHeight: 8, itemGap: 10, textStyle: { fontSize: 10.5 } },
      grid: { left: 44, right: 54, top: 30, bottom: 64 },
      xAxis: {
        type: "category",
        data: years.map((y) => (y >= 2025 ? `${y} ⚡` : String(y))),
        axisLabel: { fontWeight: 600, fontSize: 11, margin: 10 },
      },
      yAxis: [
        { type: "value", name: "Qtd.", splitLine: { lineStyle: { color: "#f1f5f9" } } },
        {
          type: "value",
          name: "Pts CAPES",
          splitLine: { show: false },
          axisLabel: { formatter: (v) => (v >= 1000 ? `${(v / 1000).toFixed(0)}k` : v) },
        },
      ],
      series: [
        { name: "Artigos", type: "bar", stack: "prod", data: artY, itemStyle: { color: "#0f2744" } },
        { name: "Softwares & Patentes", type: "bar", stack: "prod", data: pttY, itemStyle: { color: "#059669" } },
        { name: "Livros", type: "bar", stack: "prod", data: livY, itemStyle: { color: "#0284c7" } },
        { name: "Anais / Outras PTT", type: "bar", stack: "prod", data: outY, itemStyle: { color: "#94a3b8" } },
        {
          name: "Pontuação CAPES",
          type: "line",
          yAxisIndex: 1,
          smooth: true,
          data: ptsY,
          lineStyle: { color: "#f59e0b", width: 3 },
          itemStyle: { color: "#f59e0b" },
        },
      ],
    });

    cTimeline.off("click");
    cTimeline.on("click", (params) => {
      const yr = String(params.name).replace(/\D/g, "");
      if (yr.length === 4) {
        state.preset = "custom";
        state.filters.periodo = state.filters.periodo === yr ? "ALL" : yr;
        state.page = 1;
        syncControlsFromState();
        renderAll();
      }
    });
  }

  // 2. Linhas de Pesquisa (Barra Horizontal Interativa)
  const cLines = ensureChart("chart-lines");
  if (cLines) {
    const topLines = linhasResumo.slice(0, 10).reverse();
    cLines.setOption({
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        formatter: (params) => {
          const item = topLines[params[0].dataIndex];
          return `<b>${esc(item.linha_pesquisa)}</b><br/>
            <span style="color:#64748b">${esc(item.programa_short)}</span><br/>
            Produções: <b>${item.total}</b> (Artigos: ${item.artigos} | Softwares: ${item.softwares} | Patentes: ${item.patentes})<br/>
            Tempo Real 2025–26: <b>${item.rt2526}</b><br/>
            Pontuação CAPES: <b>${fmtNum(item.pontos, 1)} pts</b>`;
        },
      },
      grid: { left: 8, right: 62, top: 14, bottom: 26, containLabel: true },
      xAxis: {
        type: "value",
        splitNumber: 4,
        splitLine: { lineStyle: { color: "#f1f5f9" } },
        axisLabel: {
          hideOverlap: true,
          fontSize: 10.5,
          formatter: (v) => (v >= 1000 ? `${(v / 1000).toFixed(0)}k` : v),
        },
      },
      yAxis: {
        type: "category",
        data: topLines.map((l) => {
          const prefix = l.is_linha_foco ? "★ " : "";
          const name = l.linha_pesquisa.length > 26 ? l.linha_pesquisa.slice(0, 25) + "…" : l.linha_pesquisa;
          return `${prefix}${name}`;
        }),
        axisLabel: { fontSize: 10.5, color: "#1e293b" },
      },
      series: [
        {
          name: "Pontuação CAPES",
          type: "bar",
          barMaxWidth: 22,
          data: topLines.map((l) => ({
            value: Math.round(l.pontos),
            itemStyle: {
              color: l.is_linha_foco ? "#059669" : "#334155",
              borderRadius: [0, 6, 6, 0],
            },
          })),
          label: {
            show: true,
            position: "right",
            formatter: (p) => (p.value >= 1000 ? `${(p.value / 1000).toFixed(1)}k` : `${p.value}`),
            fontSize: 10.5,
            fontWeight: 700,
          },
        },
      ],
    });

    cLines.off("click");
    cLines.on("click", (params) => {
      const clicked = topLines[params.dataIndex];
      if (!clicked) return;
      state.preset = "custom";
      state.filters.linha = state.filters.linha === clicked.linha_pesquisa ? "ALL" : clicked.linha_pesquisa;
      state.page = 1;
      syncControlsFromState();
      refreshDependentSelects();
      renderAll();
    });
  }

  // 3. Estratos CAPES Proc. 1 (A1-A8)
  const cEstrato = ensureChart("chart-estrato");
  if (cEstrato) {
    const strata = ["A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "NC"];
    const artigos = records.filter((r) => (r.subtipo || "").toUpperCase().includes("ARTIGO"));
    const counts = strata.map((e) => artigos.filter((r) => (r.estrato || "NC") === e).length);
    const colors = ["#065f46", "#047857", "#0d9488", "#14b8a6", "#2563eb", "#3b82f6", "#64748b", "#94a3b8", "#cbd5e1"];

    cEstrato.setOption({
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      grid: { left: 40, right: 16, top: 24, bottom: 32 },
      xAxis: { type: "category", data: strata, axisLabel: { fontWeight: 700 } },
      yAxis: { type: "value", splitLine: { lineStyle: { color: "#f1f5f9" } } },
      series: [
        {
          name: "Artigos",
          type: "bar",
          data: counts.map((v, idx) => ({ value: v, itemStyle: { color: colors[idx], borderRadius: [6, 6, 0, 0] } })),
          label: { show: true, position: "top", fontSize: 11, fontWeight: 600 },
        },
      ],
    });
  }

  // 4. Benchmarking Docente (Top 15 + Linha de Media — estilo StelaTek)
  const cDoc = ensureChart("chart-docentes");
  if (cDoc) {
    const topDocs = [...docentesResumo].sort((a, b) => b.pontos - a.pontos).slice(0, 15).reverse();
    cDoc.setOption({
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        formatter: (params) => {
          const d = topDocs[params[0].dataIndex];
          return `<b>${esc(d.nome)}</b> (${esc(d.ies_polo)})<br/>
            Programa: ${esc(d.programa_short)}<br/>
            Produções: <b>${d.total}</b> (Art: ${d.artigos} | SW: ${d.softwares} | Pat: ${d.patentes})<br/>
            Pontuação CAPES: <b>${fmtNum(d.pontos, 1)} pts</b> (${esc(d.statusMedia)})`;
        },
      },
      grid: { left: 8, right: 34, top: 34, bottom: 26, containLabel: true },
      xAxis: {
        type: "value",
        splitNumber: 4,
        splitLine: { lineStyle: { color: "#f1f5f9" } },
        axisLabel: {
          hideOverlap: true,
          fontSize: 10.5,
          formatter: (v) => (v >= 1000 ? `${(v / 1000).toFixed(0)}k` : v),
        },
      },
      yAxis: {
        type: "category",
        data: topDocs.map((d) => {
          const star = d.is_foco ? "★ " : "";
          const tag = state.filters.programa === "ALL" ? (d.cd_programa === "12001015038P1" ? " [BIO]" : " [PPGAD]") : "";
          const maxLen = tag ? 17 : 22;
          const nm = d.nome.length > maxLen ? d.nome.slice(0, maxLen - 1) + "…" : d.nome;
          return `${star}${nm}${tag}`;
        }),
        axisLabel: { fontSize: 10.5 },
      },
      series: [
        {
          name: "Pontos CAPES",
          type: "bar",
          barMaxWidth: 18,
          data: topDocs.map((d) => ({
            value: Math.round(d.pontos),
            itemStyle: {
              color: d.is_foco ? "#d97706" : d.pontos >= avgDocPts ? "#0f2744" : "#94a3b8",
              borderRadius: [0, 5, 5, 0],
            },
          })),
          markLine: {
            symbol: "none",
            lineStyle: { color: "#dc2626", type: "dashed", width: 2 },
            label: {
              formatter: `Média: ${fmtNum(Math.round(avgDocPts))} pts`,
              position: "end",
              distance: 4,
              color: "#dc2626",
              fontWeight: 700,
              fontSize: 10.5,
            },
            data: [{ xAxis: Math.round(avgDocPts) }],
          },
        },
      ],
    });

    cDoc.off("click");
    cDoc.on("click", (params) => {
      const clicked = topDocs[params.dataIndex];
      if (!clicked) return;
      state.preset = "custom";
      state.filters.docente = state.filters.docente === clicked.nome ? "ALL" : clicked.nome;
      state.page = 1;
      syncControlsFromState();
      renderAll();
    });
  }
}

function renderLinhasTable(linhasResumo) {
  const tbody = document.getElementById("tbody-linhas");
  if (!linhasResumo.length) {
    tbody.innerHTML = `<tr><td colspan="10" class="py-8 text-center text-slate-400">Nenhuma linha de pesquisa para os filtros atuais.</td></tr>`;
    return;
  }
  tbody.innerHTML = linhasResumo
    .map(
      (l) => `
      <tr class="cursor-pointer" data-linha="${esc(l.linha_pesquisa)}">
        <td class="px-3 py-2.5 font-medium text-slate-700">${esc(l.programa_short)}</td>
        <td class="px-3 py-2.5">
          <div class="font-semibold text-slate-900">${esc(l.linha_pesquisa)}</div>
          ${l.is_linha_foco ? `<span class="badge badge-focus mt-1">★ Linha Foco (Horllys / Solange)</span>` : ""}
        </td>
        <td class="px-3 py-2.5 text-right">${fmtNum(l.qtd_projetos)}</td>
        <td class="px-3 py-2.5 text-right font-bold text-slate-900">${fmtNum(l.total)}</td>
        <td class="px-3 py-2.5 text-right">${fmtNum(l.artigos)}</td>
        <td class="px-3 py-2.5 text-right font-semibold text-cyan-700">${fmtNum(l.softwares)}</td>
        <td class="px-3 py-2.5 text-right font-semibold text-orange-700">${fmtNum(l.patentes)}</td>
        <td class="px-3 py-2.5 text-right font-semibold text-emerald-700">${fmtNum(l.rt2526)}</td>
        <td class="px-3 py-2.5 text-right">${fmtNum(l.comDiscente)}</td>
        <td class="px-3 py-2.5 text-right font-extrabold text-slate-900">${fmtNum(l.pontos, 1)}</td>
      </tr>`
    )
    .join("");

  tbody.querySelectorAll("tr[data-linha]").forEach((tr) => {
    tr.addEventListener("click", () => {
      const lp = tr.dataset.linha;
      state.preset = "custom";
      state.filters.linha = state.filters.linha === lp ? "ALL" : lp;
      state.page = 1;
      syncControlsFromState();
      refreshDependentSelects();
      renderAll();
    });
  });
}

function renderDocentesTable(docentesResumo) {
  const tbody = document.getElementById("tbody-docentes");
  if (!docentesResumo.length) {
    tbody.innerHTML = `<tr><td colspan="10" class="py-8 text-center text-slate-400">Nenhum docente encontrado no recorte atual.</td></tr>`;
    return;
  }
  tbody.innerHTML = docentesResumo
    .map((d) => {
      const statusCls =
        d.statusMedia === "Sem produção no período"
          ? "bg-red-100 text-red-700"
          : d.statusMedia === "Acima da Média"
          ? "bg-emerald-100 text-emerald-800"
          : d.statusMedia === "Na Média"
          ? "bg-sky-100 text-sky-800"
          : "bg-slate-100 text-slate-600";
      const orcidHtml = d.orcid
        ? `<a href="https://orcid.org/${esc(d.orcid)}" target="_blank" class="text-xs text-emerald-700 hover:underline" onclick="event.stopPropagation()">ORCID: ${esc(d.orcid)}</a>`
        : "";
      return `
      <tr class="cursor-pointer" data-doc="${esc(d.nome)}">
        <td class="px-3 py-2.5">
          <div class="font-semibold text-slate-900">${d.is_foco ? "⭐ " : ""}${esc(d.nome)}${d.is_foco ? ' <span class="badge badge-focus ml-1">Coordenação</span>' : ""}</div>
          <div class="flex flex-wrap items-center gap-2 mt-0.5">
            <span class="text-xs text-slate-500">${esc(d.categoria)}${d.bolsa_pq && !["NA", "N/A", "-"].includes(d.bolsa_pq.toUpperCase()) ? ` • PQ ${esc(d.bolsa_pq)}` : ""}</span>
            ${orcidHtml}
          </div>
        </td>
        <td class="px-3 py-2.5 text-xs font-medium text-slate-700">${esc(d.programa_short)}</td>
        <td class="px-3 py-2.5 text-xs font-bold text-slate-700">${esc(d.ies_polo)}</td>
        <td class="px-3 py-2.5 text-xs text-slate-600 max-w-xs">${esc(d.linhas.slice(0, 2).join(" • ") || "—")}</td>
        <td class="px-3 py-2.5 text-right font-bold">${fmtNum(d.total)}</td>
        <td class="px-3 py-2.5 text-right">${fmtNum(d.artigos)}</td>
        <td class="px-3 py-2.5 text-right font-semibold text-cyan-700">${fmtNum(d.softwares)}</td>
        <td class="px-3 py-2.5 text-right font-semibold text-orange-700">${fmtNum(d.patentes)}</td>
        <td class="px-3 py-2.5 text-right font-semibold text-emerald-700">${fmtNum(d.rt2526)}</td>
        <td class="px-3 py-2.5 text-right">
          <div class="font-extrabold text-slate-900">${fmtNum(d.pontos, 1)}</div>
          <span class="inline-block mt-0.5 px-2 py-0.5 rounded-full text-[10px] font-bold ${statusCls}">${esc(d.statusMedia)}</span>
        </td>
      </tr>`;
    })
    .join("");

  tbody.querySelectorAll("tr[data-doc]").forEach((tr) => {
    tr.addEventListener("click", () => {
      const nm = tr.dataset.doc;
      state.preset = "custom";
      state.filters.docente = state.filters.docente === nm ? "ALL" : nm;
      state.activeTab = "catalogo";
      state.page = 1;
      syncControlsFromState();
      switchTab("catalogo");
      renderAll();
    });
  });
}

function getFilteredDiscentes() {
  const f = state.filters;
  const q = (f.busca || "").trim().toLowerCase();
  return (state.raw?.discentes || []).filter((d) => {
    if (f.programa !== "ALL" && d.cd_programa !== f.programa) return false;
    if (f.polo !== "ALL" && (d.ies_polo || "").toUpperCase() !== f.polo.toUpperCase()) return false;
    if (f.docente !== "ALL" && d.orientador !== f.docente) return false;
    if (q) {
      const hay = [d.nome, d.orientador, d.titulo_tese, d.situacao, d.grau].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function renderDiscentesTable() {
  const list = getFilteredDiscentes();
  const mat = list.filter((d) => (d.situacao || "").toUpperCase().includes("MATRICULADO"));
  const tit = list.filter((d) => (d.situacao || "").toUpperCase().includes("TITULADO"));
  const des = list.filter((d) => /DESLIGADO|ABANDONOU/i.test(d.situacao || ""));
  const mesesArr = tit.map((d) => d.meses_titulacao).filter((m) => typeof m === "number" && m > 0);
  const tmt = mesesArr.length ? (mesesArr.reduce((s, m) => s + m, 0) / mesesArr.length).toFixed(1) : "—";

  const bar = document.getElementById("discentes-summary-bar");
  if (bar) {
    bar.innerHTML = `
      <span class="badge badge-capes">Total: ${fmtNum(list.length)}</span>
      <span class="badge badge-oa">Matriculados: ${fmtNum(mat.length)}</span>
      <span class="badge badge-focus">Titulados: ${fmtNum(tit.length)}</span>
      <span class="badge badge-pat">Deslig./Aband.: ${fmtNum(des.length)}</span>
      <span class="badge badge-soft">⏱ TMT Médio: ${tmt} meses</span>
    `;
  }

  const tbody = document.getElementById("tbody-discentes");
  if (!tbody) return;
  if (!list.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="py-8 text-center text-slate-400">Nenhum discente encontrado para os filtros selecionados.</td></tr>`;
    return;
  }

  tbody.innerHTML = list
    .slice(0, 300)
    .map((d) => {
      const sit = (d.situacao || "").toUpperCase();
      const sitCls = sit.includes("TITULADO")
        ? "bg-emerald-100 text-emerald-800"
        : sit.includes("MATRICULADO")
        ? "bg-sky-100 text-sky-800"
        : "bg-amber-100 text-amber-800";
      return `
      <tr>
        <td class="px-3 py-2.5">
          <div class="font-semibold text-slate-900">${esc(d.nome)}</div>
          <div class="text-[11px] text-slate-500">Matrícula: ${esc(d.dt_matricula || "—")}</div>
        </td>
        <td class="px-3 py-2.5 text-xs">
          <div class="font-semibold text-slate-800">${esc(d.programa_short)}</div>
          <div class="text-slate-500">${esc(d.ies_polo)}</div>
        </td>
        <td class="px-3 py-2.5 text-xs font-medium text-slate-700">${esc(d.grau)}</td>
        <td class="px-3 py-2.5 text-xs">
          <span class="inline-block px-2 py-0.5 rounded-full text-[10px] font-bold ${sitCls}">${esc(d.situacao)}</span>
          <div class="text-[11px] text-slate-500 mt-0.5">${d.ano_ultimo_registro}</div>
        </td>
        <td class="px-3 py-2.5 text-right font-bold text-slate-800">${d.meses_titulacao ? `${d.meses_titulacao} m` : "—"}</td>
        <td class="px-3 py-2.5 text-xs text-slate-700">${esc(d.orientador || "—")}</td>
        <td class="px-3 py-2.5 text-xs text-slate-600 max-w-xs">${esc(d.titulo_tese || "—")}</td>
      </tr>`;
    })
    .join("");
}

function renderPttTable(records) {
  const items = records.filter((r) => r.is_software || r.is_patente || (r.tipo || "").toUpperCase().includes("TÉCNICA"));
  const sw = items.filter((r) => r.is_software);
  const pat = items.filter((r) => r.is_patente);
  document.getElementById("ptt-summary-bar").innerHTML = `
    <span class="badge badge-soft">Softwares / Aplicativos: ${sw.length} (${sw.filter((s) => s.registro_software).length} registrados)</span>
    <span class="badge badge-pat">Patentes: ${pat.length}</span>
    <span class="badge badge-capes">Outras Técnicas / PTT: ${items.length - sw.length - pat.length}</span>
  `;

  const tbody = document.getElementById("tbody-ptt");
  if (!items.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="py-8 text-center text-slate-400">Nenhuma produção técnica, software ou patente no filtro atual. Dica: use o botão "Importar XML Lattes" para trazer registros de 2025–2026!</td></tr>`;
    return;
  }

  tbody.innerHTML = items
    .slice(0, 200)
    .map(
      (r) => `
      <tr class="cursor-pointer" data-id="${esc(r.id)}">
        <td class="px-3 py-2.5 font-bold text-slate-800">${r.ano}</td>
        <td class="px-3 py-2.5">
          ${
            r.is_software
              ? `<span class="badge badge-soft">💻 Software</span>`
              : r.is_patente
              ? `<span class="badge badge-pat">📜 Patente</span>`
              : `<span class="badge badge-capes">${esc(r.subtipo)}</span>`
          }
          <div class="text-[11px] text-slate-500 mt-1">${esc(r.programa_short)}</div>
        </td>
        <td class="px-3 py-2.5">
          <div class="font-semibold text-slate-900">${esc(r.titulo)}</div>
          <div class="text-xs text-slate-500 mt-0.5">${esc(r.linha_pesquisa)}</div>
        </td>
        <td class="px-3 py-2.5 text-xs text-slate-700">${esc((r.docentes?.length ? r.docentes : r.autores || []).slice(0, 3).join("; "))}</td>
        <td class="px-3 py-2.5 text-xs">
          ${r.registro_software ? `<span class="font-bold text-emerald-700">✔ Registrado</span>` : `<span class="text-slate-400">Não informado</span>`}
          ${r.codigo_registro ? `<div class="font-mono text-[11px] text-slate-700 mt-0.5">${esc(r.codigo_registro)}</div>` : ""}
        </td>
        <td class="px-3 py-2.5 text-xs text-slate-600">${esc(r.ptt_qualidade || r.veiculo || "—")}</td>
        <td class="px-3 py-2.5">${getSourceBadge(r.fonte)}</td>
        <td class="px-3 py-2.5 text-right font-extrabold text-slate-900">${fmtNum(r.pontos_capes, 1)}</td>
      </tr>`
    )
    .join("");

  tbody.querySelectorAll("tr[data-id]").forEach((tr) => {
    tr.addEventListener("click", () => openDetailModal(tr.dataset.id));
  });
}

function renderCatalogTable(records) {
  const totalPages = Math.max(1, Math.ceil(records.length / state.pageSize));
  if (state.page > totalPages) state.page = totalPages;
  const start = (state.page - 1) * state.pageSize;
  const slice = records.slice(start, start + state.pageSize);

  document.getElementById("catalog-count").textContent =
    `Exibindo ${records.length ? start + 1 : 0}–${Math.min(start + state.pageSize, records.length)} de ${fmtNum(records.length)} produções`;
  document.getElementById("page-indicator").textContent = `Página ${state.page} de ${totalPages}`;
  document.getElementById("btn-prev-page").disabled = state.page <= 1;
  document.getElementById("btn-next-page").disabled = state.page >= totalPages;

  const tbody = document.getElementById("tbody-catalog");
  if (!slice.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="py-10 text-center text-slate-400">Nenhuma produção corresponde aos filtros selecionados.</td></tr>`;
    return;
  }

  tbody.innerHTML = slice
    .map((r) => {
      const est = r.estrato || "NC";
      const doiLink = r.doi
        ? `<a href="https://doi.org/${esc(r.doi)}" target="_blank" class="text-xs text-sky-700 hover:underline" onclick="event.stopPropagation()">DOI ↗</a>`
        : "";
      return `
      <tr class="cursor-pointer" data-id="${esc(r.id)}">
        <td class="px-3 py-2.5 font-bold text-slate-800 whitespace-nowrap">${r.ano}</td>
        <td class="px-3 py-2.5">
          <div class="font-semibold text-slate-900 leading-snug">${esc(r.titulo)}</div>
          <div class="flex flex-wrap items-center gap-2 mt-1">
            <span class="text-xs text-slate-500">${esc(r.veiculo || r.subtipo)}</span>
            ${doiLink}
            ${r.tem_discente_ou_egresso ? `<span class="text-[10px] font-semibold bg-indigo-50 text-indigo-700 px-1.5 py-0.5 rounded">+Discente</span>` : ""}
            ${r.codigo_registro ? `<span class="text-[10px] font-mono bg-cyan-50 text-cyan-800 px-1.5 py-0.5 rounded">Reg: ${esc(r.codigo_registro)}</span>` : ""}
          </div>
        </td>
        <td class="px-3 py-2.5 text-xs">
          <div class="font-semibold text-slate-800">${esc(r.programa_short)}</div>
          <div class="text-slate-500 mt-0.5">${esc(r.linha_pesquisa)}</div>
        </td>
        <td class="px-3 py-2.5 text-xs text-slate-700">
          ${esc((r.docentes?.length ? r.docentes : r.autores || []).slice(0, 3).join("; "))}
          ${(r.docentes?.length || 0) > 3 ? ` <span class="text-slate-400">+${r.docentes.length - 3}</span>` : ""}
        </td>
        <td class="px-3 py-2.5 text-xs font-medium text-slate-700">${esc(r.subtipo)}</td>
        <td class="px-3 py-2.5 text-center">
          <span class="estrato-pill estrato-${esc(est)}">${esc(est)}</span>
        </td>
        <td class="px-3 py-2.5">${getSourceBadge(r.fonte)}</td>
        <td class="px-3 py-2.5 text-right font-extrabold text-slate-900">${fmtNum(r.pontos_capes, 1)}</td>
      </tr>`;
    })
    .join("");

  tbody.querySelectorAll("tr[data-id]").forEach((tr) => {
    tr.addEventListener("click", () => openDetailModal(tr.dataset.id));
  });
}

function openDetailModal(id) {
  const r = state.producoes.find((x) => x.id === id);
  if (!r) return;
  document.getElementById("detail-title").textContent = r.titulo;
  document.getElementById("detail-body").innerHTML = `
    <div class="grid grid-cols-1 md:grid-cols-2 gap-3 text-sm">
      <div class="bg-slate-50 p-3 rounded-lg">
        <div class="text-xs text-slate-500 uppercase font-semibold">Programa & Linha de Pesquisa</div>
        <div class="font-bold text-slate-900 mt-1">${esc(r.programa_short)} (${esc(r.cd_programa)})</div>
        <div class="text-slate-700 mt-0.5">${esc(r.linha_pesquisa)}</div>
        <div class="text-xs text-slate-500 mt-1">Origem da linha: ${esc(r.linha_origem)} • Polos: ${esc((r.polos_ies || []).join(", "))}</div>
      </div>
      <div class="bg-slate-50 p-3 rounded-lg">
        <div class="text-xs text-slate-500 uppercase font-semibold">Avaliação CAPES & Impacto</div>
        <div class="flex items-center gap-2 mt-1">
          <span class="estrato-pill estrato-${esc(r.estrato || "NC")}">${esc(r.estrato || "NC")}</span>
          <span class="font-extrabold text-emerald-700 text-base">${fmtNum(r.pontos_capes, 1)} pontos CAPES</span>
        </div>
        <div class="text-xs text-slate-600 mt-1">
          Citações OpenAlex: <b>${r.citacoes || 0}</b> • H-index periódico: <b>${r.h_index_veiculo ?? "—"}</b> • Acesso Aberto: <b>${r.acesso_aberto ? "Sim" : "Não"}</b>
        </div>
      </div>
    </div>
    <div class="mt-3 space-y-2 text-sm">
      <div><span class="font-semibold text-slate-600">Ano / Tipo / Subtipo:</span> ${r.ano} • ${esc(r.tipo)} • ${esc(r.subtipo)}</div>
      <div><span class="font-semibold text-slate-600">Periódico / Veículo / Plataforma:</span> ${esc(r.veiculo || "—")} ${r.issn ? `(ISSN/ISBN: ${esc(r.issn)})` : ""}</div>
      ${r.projeto ? `<div><span class="font-semibold text-slate-600">Projeto Vinculado:</span> ${esc(r.projeto)}</div>` : ""}
      ${r.codigo_registro ? `<div><span class="font-semibold text-slate-600">Registro / Depósito INPI:</span> <span class="font-mono font-bold text-emerald-700">${esc(r.codigo_registro)}</span></div>` : ""}
      ${r.ptt_qualidade ? `<div><span class="font-semibold text-slate-600">Atributos PTT (Inovação / Complexidade):</span> ${esc(r.ptt_qualidade)}</div>` : ""}
      <div><span class="font-semibold text-slate-600">Docentes Vinculados:</span> ${esc((r.docentes || []).join("; ") || "—")}</div>
      <div><span class="font-semibold text-slate-600">Lista Completa de Autores:</span> ${esc((r.autores || []).join("; ") || "—")}</div>
      <div class="pt-2 flex flex-wrap gap-2 items-center">
        ${getSourceBadge(r.fonte)}
        ${r.tem_discente_ou_egresso ? `<span class="badge badge-oa">Coautoria com Discente/Egresso</span>` : ""}
        ${r.doi ? `<a href="https://doi.org/${esc(r.doi)}" target="_blank" class="text-xs font-semibold text-sky-700 hover:underline">Abrir DOI (https://doi.org/${esc(r.doi)}) ↗</a>` : ""}
      </div>
    </div>
  `;
  document.getElementById("modal-detail").classList.remove("hidden");
}

function renderWeightsModal() {
  const container = document.getElementById("weights-grid");
  container.innerHTML = Object.entries(WEIGHT_LABELS)
    .map(
      ([k, label]) => `
      <label class="flex items-center justify-between gap-2 bg-slate-50 px-3 py-2 rounded-lg border border-slate-200">
        <span class="text-xs font-semibold text-slate-700">${esc(label)}</span>
        <input type="number" step="5" min="0" data-weight-key="${esc(k)}" value="${state.weights[k] ?? 0}"
          class="w-20 text-right font-bold text-sm border border-slate-300 rounded px-2 py-1 focus:outline-none focus:border-emerald-600" />
      </label>`
    )
    .join("");
}

function switchTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("hidden", p.id !== `panel-${tabName}`);
  });
  setTimeout(() => {
    Object.values(state.charts).forEach((ch) => ch && ch.resize());
  }, 50);
}

function renderAll() {
  const filtered = getFilteredRecords();
  const linhasResumo = aggregateByLine(filtered);
  const { list: docentesResumo, avgPts } = aggregateByDocente(filtered);

  renderKPIs(filtered, linhasResumo, docentesResumo);
  renderCharts(filtered, linhasResumo, docentesResumo, avgPts);
  renderLinhasTable(linhasResumo);
  renderDocentesTable(docentesResumo);
  renderDiscentesTable();
  renderPttTable(filtered);
  renderCatalogTable(filtered);

  // Guarda ultimos agregados para exportacao imediata
  state._lastFiltered = filtered;
  state._lastLinhas = linhasResumo;
  state._lastDocentes = docentesResumo;
}

function bindEvents() {
  document.querySelectorAll(".preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => applyPreset(btn.dataset.preset));
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  const onFilterChange = (rebuildDeps = false) => {
    state.preset = "custom";
    state.filters.onlyLinhasFoco = false;
    state.filters.onlyDocentesFoco = false;
    state.filters.programa = document.getElementById("filter-programa").value;
    state.filters.polo = document.getElementById("filter-polo").value;
    state.filters.linha = document.getElementById("filter-linha").value;
    state.filters.docente = document.getElementById("filter-docente").value;
    state.filters.periodo = document.getElementById("filter-periodo").value;
    state.filters.subtipo = document.getElementById("filter-subtipo").value;
    state.filters.fonte = document.getElementById("filter-fonte").value;
    state.page = 1;
    if (rebuildDeps) refreshDependentSelects();
    syncControlsFromState();
    renderAll();
  };

  document.getElementById("filter-programa").addEventListener("change", () => onFilterChange(true));
  document.getElementById("filter-polo").addEventListener("change", () => onFilterChange(true));
  document.getElementById("filter-linha").addEventListener("change", () => onFilterChange(true));
  document.getElementById("filter-docente").addEventListener("change", () => onFilterChange(false));
  document.getElementById("filter-periodo").addEventListener("change", () => onFilterChange(false));
  document.getElementById("filter-subtipo").addEventListener("change", () => onFilterChange(false));
  document.getElementById("filter-fonte").addEventListener("change", () => onFilterChange(false));

  let searchTimer = null;
  document.getElementById("filter-busca").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.filters.busca = e.target.value;
      state.page = 1;
      renderAll();
    }, 180);
  });

  document.getElementById("btn-reset-filters").addEventListener("click", () => {
    state.filters.busca = "";
    applyPreset("coordenados-uft");
  });

  // Paginacao
  document.getElementById("btn-prev-page").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      renderCatalogTable(state._lastFiltered || []);
    }
  });
  document.getElementById("btn-next-page").addEventListener("click", () => {
    state.page += 1;
    renderCatalogTable(state._lastFiltered || []);
  });

  // Exportacoes
  document.getElementById("btn-export-csv").addEventListener("click", () => {
    exportFilteredCsv(state._lastFiltered || [], "hm_scibi_filtrado");
  });
  document.getElementById("btn-export-xlsx").addEventListener("click", () => {
    exportFilteredExcel({
      records: state._lastFiltered || [],
      linhasResumo: state._lastLinhas || [],
      docentesResumo: state._lastDocentes || [],
      discentesResumo: getFilteredDiscentes(),
      activeFiltersLabel: getActiveFiltersDescription(),
      meta: state.raw?.meta,
    });
  });

  // Modal Pesos CAPES
  document.getElementById("btn-open-weights").addEventListener("click", () => {
    renderWeightsModal();
    document.getElementById("modal-weights").classList.remove("hidden");
  });
  document.getElementById("btn-close-weights").addEventListener("click", () => {
    document.getElementById("modal-weights").classList.add("hidden");
  });
  document.getElementById("btn-apply-weights").addEventListener("click", () => {
    document.querySelectorAll("[data-weight-key]").forEach((inp) => {
      state.weights[inp.dataset.weightKey] = Number(inp.value || 0);
    });
    recalcAllScores();
    document.getElementById("modal-weights").classList.add("hidden");
    renderAll();
  });
  document.getElementById("btn-reset-weights").addEventListener("click", () => {
    state.weights = { ...(state.raw?.meta?.capes_weights || {}) };
    renderWeightsModal();
  });

  const updateSavedLattesInfo = () => {
    try {
      const saved = JSON.parse(localStorage.getItem(LATTES_STORAGE_KEY) || "[]");
      const el = document.getElementById("lattes-saved-info");
      if (el) {
        el.textContent = saved.length
          ? `💾 ${saved.length} produções importadas via Lattes estão salvas neste navegador (persistem ao recarregar).`
          : "Nenhuma importação local salva neste navegador.";
      }
    } catch {
      // ignore
    }
  };

  // Modal Lattes XML / HTML Local
  document.getElementById("btn-open-lattes").addEventListener("click", () => {
    document.getElementById("lattes-status").textContent = "";
    updateSavedLattesInfo();
    document.getElementById("modal-lattes").classList.remove("hidden");
  });
  document.getElementById("btn-close-lattes").addEventListener("click", () => {
    document.getElementById("modal-lattes").classList.add("hidden");
  });
  document.getElementById("lattes-programa").addEventListener("change", updateLattesLinesSelect);
  document.getElementById("btn-clear-lattes")?.addEventListener("click", () => {
    localStorage.removeItem(LATTES_STORAGE_KEY);
    state.producoes = state.producoes.filter((r) => !String(r.fonte || "").startsWith("LATTES_"));
    updateSavedLattesInfo();
    document.getElementById("lattes-status").innerHTML = `<span class="text-slate-600 font-semibold">Importações locais removidas.</span>`;
    refreshDependentSelects();
    renderAll();
  });
  document.getElementById("btn-process-lattes").addEventListener("click", async () => {
    const files = Array.from(document.getElementById("lattes-file-input").files || []);
    const statusEl = document.getElementById("lattes-status");
    if (!files.length) {
      statusEl.textContent = "Selecione um ou mais arquivos .xml ou .html do Lattes.";
      return;
    }
    const cdPrograma = document.getElementById("lattes-programa").value;
    const progObj = state.raw.programs.find((p) => p.code === cdPrograma);
    const linhaPesquisa = document.getElementById("lattes-linha").value || "NÃO INFORMADA";
    const minYear = parseInt(document.getElementById("lattes-min-year").value || "2025", 10);

    statusEl.innerHTML = `<span class="text-sky-700 font-semibold">⏳ Lendo arquivo(s) e consultando estratos A1–A8 no OpenAlex...</span>`;
    let totalParsed = 0;
    let totalAdded = 0;
    const newlySaved = [];

    for (const file of files) {
      try {
        const { records } = await parseLattesFile(file, {
          cdPrograma,
          programaShort: progObj?.short_name || cdPrograma,
          linhaPesquisa,
          minYear,
          isLinhaFoco: true,
        });
        totalParsed += records.length;
        const unique = deduplicateIncoming(state.producoes, records);
        await enrichRecordsWithOpenAlexIssn(unique);
        for (const r of unique) r.pontos_capes = computeScore(r, state.weights);
        state.producoes.unshift(...unique);
        newlySaved.push(...unique);
        totalAdded += unique.length;
      } catch (err) {
        statusEl.textContent = `Erro em ${file.name}: ${err.message}`;
        return;
      }
    }

    try {
      const prev = JSON.parse(localStorage.getItem(LATTES_STORAGE_KEY) || "[]");
      localStorage.setItem(LATTES_STORAGE_KEY, JSON.stringify([...newlySaved, ...prev]));
    } catch {
      // ignore quota error
    }

    updateSavedLattesInfo();
    statusEl.innerHTML = `<span class="text-emerald-700 font-bold">✔ Sucesso: ${totalParsed} produções lidas, ${totalAdded} novas adicionadas e salvas no navegador!</span>`;
    refreshDependentSelects();
    renderAll();
  });

  // Modal Detalhe
  document.getElementById("btn-close-detail").addEventListener("click", () => {
    document.getElementById("modal-detail").classList.add("hidden");
  });
  document.getElementById("modal-detail").addEventListener("click", (e) => {
    if (e.target.id === "modal-detail") e.target.classList.add("hidden");
  });

  // Resize responsivo dos graficos
  window.addEventListener("resize", () => {
    Object.values(state.charts).forEach((ch) => ch && ch.resize());
  });
}

async function init() {
  try {
    const resp = await fetch("./data/ppg_bi_data.json");
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    state.raw = data;
    state.producoes = data.producoes || [];
    state.weights = { ...(data.meta?.capes_weights || {}) };

    // Restaura producoes importadas localmente via Lattes (persistem apos F5)
    try {
      const savedLattes = JSON.parse(localStorage.getItem(LATTES_STORAGE_KEY) || "[]");
      if (Array.isArray(savedLattes) && savedLattes.length) {
        const uniqueSaved = deduplicateIncoming(state.producoes, savedLattes);
        for (const r of uniqueSaved) r.pontos_capes = computeScore(r, state.weights);
        state.producoes.unshift(...uniqueSaved);
      }
    } catch {
      // ignore invalid storage
    }

    // Header metadata
    const genDate = data.meta?.generated_at ? new Date(data.meta.generated_at).toLocaleString("pt-BR") : "";
    document.getElementById("meta-updated").textContent =
      `CAPES ${data.meta?.capes_cycle_label || "2021–2024"} + OpenAlex 2025–2026 • Atualizado em ${genDate}`;

    // Banner de Coordenacoes monitoradas
    const uftBioDocs = (data.docentes || []).filter((d) => d.cd_programa === "12001015038P1" && d.ies_polo === "UFT").length;
    const uftPpgadDocs = (data.docentes || []).filter((d) => d.cd_programa === "16003012005P0" && d.ies_polo === "UFT").length;
    document.getElementById("focus-lines-chips").innerHTML = [
      `<span class="inline-block bg-white/10 border border-white/20 text-white text-[11px] px-2.5 py-0.5 rounded-full"><b>🧬 BIONORTE (Polo UFT):</b> Coord. Prof. Dr. Horllys Gomes Barreto • ${uftBioDocs} docentes (quadro 2024)</span>`,
      `<span class="inline-block bg-white/10 border border-white/20 text-white text-[11px] px-2.5 py-0.5 rounded-full"><b>🌱 PPGAD (UFT):</b> Coord. Profa. Dra. Solange Aparecida Ságio • ${uftPpgadDocs} docentes (quadro 2024)</span>`,
    ].join("");

    populateSelectOptions();
    bindEvents();

    // Revela o layout ANTES de inicializar o ECharts para evitar largura 100px inicial
    document.getElementById("loading-screen").classList.add("hidden");
    document.getElementById("app-shell").classList.remove("hidden");

    applyPreset("coordenados-uft");
    requestAnimationFrame(() => {
      Object.values(state.charts).forEach((ch) => ch && ch.resize());
    });
  } catch (err) {
    document.getElementById("loading-screen").innerHTML = `
      <div class="max-w-lg mx-auto bg-white p-6 rounded-2xl border border-red-200 shadow-sm text-center">
        <div class="text-red-600 font-bold text-lg mb-2">Não foi possível carregar os dados do BI</div>
        <p class="text-sm text-slate-600 mb-3">${esc(err.message)}</p>
        <p class="text-xs text-slate-500">Execute <code>python etl/build_dataset.py</code> e abra a pasta <code>docs/</code> via servidor HTTP (ex.: <code>python -m http.server 8000 --directory docs</code>) ou GitHub Pages.</p>
      </div>
    `;
  }
}

init();
