/**
 * Importador 100% local (client-side) de arquivos do Curriculo Lattes:
 * - XML oficial exportado pelo pesquisador (todos os tipos: Artigos, Aceitos, Softwares, Patentes,
 *   Livros/Capitulos, Trabalhos em Anais e Producoes Tecnicas/PTT).
 * - HTML publico salvo pelo visitante (Ctrl+S na pagina do Lattes -> "Pagina da Web, somente HTML").
 * - Enriquecimento automatico de estrato A1-A8 via OpenAlex (consulta gratuita por ISSN).
 *
 * Nenhum dado sai do navegador do coordenador (conformidade LGPD + Custo Zero).
 */

function normText(str) {
  return (str || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-zA-Z0-9\s]/g, " ")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

function normDoi(doi) {
  return (doi || "")
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\/(dx\.)?doi\.org\//, "");
}

function estimateStratumProc1(hIndex, meanCitedness2yr, isInDoaj) {
  const c2 = Number(meanCitedness2yr || 0);
  const hi = Number(hIndex || 0);
  if (c2 >= 5.0 || hi >= 120) return "A1";
  if (c2 >= 3.2 || hi >= 75) return "A2";
  if (c2 >= 2.0 || hi >= 45) return "A3";
  if (c2 >= 1.2 || hi >= 25) return "A4";
  if (c2 >= 0.7 || hi >= 15) return "A5";
  if (c2 >= 0.35 || hi >= 8) return "A6";
  if (c2 > 0.10 || hi >= 3 || isInDoaj) return "A7";
  if (hi >= 1 || c2 > 0) return "A8";
  return "NC";
}

function baseRecord(opts, extra) {
  const { cdPrograma, programaShort, linhaPesquisa, isLinhaFoco = true, nomeDocente, fonte } = opts;
  return {
    id: extra.id,
    ano: extra.ano,
    cd_programa: cdPrograma,
    programa_short: programaShort,
    linha_pesquisa: linhaPesquisa,
    linha_origem: fonte === "LATTES_HTML_LOCAL" ? "LATTES_HTML_LOCAL" : "LATTES_LOCAL",
    projeto: "",
    tipo: extra.tipo || "BIBLIOGRÁFICA",
    subtipo: extra.subtipo || "ARTIGO EM PERIÓDICO",
    titulo: extra.titulo || "",
    veiculo: extra.veiculo || "",
    issn: extra.issn || "",
    doi: extra.doi || "",
    url: extra.url || "",
    idioma: extra.idioma || "",
    estrato: "NC",
    h_index_veiculo: null,
    citacoes: 0,
    acesso_aberto: false,
    is_software: Boolean(extra.is_software),
    is_patente: Boolean(extra.is_patente),
    registro_software: Boolean(extra.registro_software),
    codigo_registro: extra.codigo_registro || "",
    ptt_qualidade: extra.ptt_qualidade || "",
    transf_tecnologica: false,
    glosa: false,
    fonte: fonte || "LATTES_XML_LOCAL",
    autores: extra.autores || [nomeDocente],
    docentes: [nomeDocente],
    docente_ids: [],
    polos_ies: ["UFT"],
    tem_discente_ou_egresso: false,
    is_docente_foco: nomeDocente.includes("HORLLYS") || nomeDocente.includes("SOLANGE"),
    is_linha_foco: isLinhaFoco,
    pontos_capes: 0,
  };
}

function parsePublicLattesHtml(htmlText, fileName, options) {
  const parser = new DOMParser();
  const doc = parser.parseFromString(htmlText, "text/html");
  const rawTitle = doc.querySelector("h2.nome, .nome, title")?.textContent || fileName.replace(/\.html?$/i, "");
  const nomeDocente = rawTitle.replace(/Curr[ií]culo do Sistema de Curr[ií]culos Lattes\s*\(?/i, "").replace(/\)$/, "").trim().toUpperCase();
  const minYear = options.minYear || 2025;
  const records = [];
  const opts = { ...options, nomeDocente, fonte: "LATTES_HTML_LOCAL" };

  // No HTML publico do Lattes, as producoes ficam em blocos .artigo-completo ou .layout-cell-pad-5
  doc.querySelectorAll(".artigo-completo, .layout-cell-pad-5").forEach((el, idx) => {
    const txt = (el.textContent || "").replace(/\s+/g, " ").trim();
    if (txt.length < 25 || txt.length > 900) return;

    const yearMatch = txt.match(/\b(202[1-6])\b/);
    if (!yearMatch) return;
    const ano = parseInt(yearMatch[1], 10);
    if (ano < minYear) return;

    const doiLink = el.querySelector('a[href*="doi.org"]')?.getAttribute("href") || "";
    const doiMatch = txt.match(/\b10\.\d{4,9}\/[-._;()/:A-Z0-9]+/i);
    const doi = normDoi(doiLink || (doiMatch ? doiMatch[0] : ""));

    const issnEl = el.querySelector("img[src*='issn'], .issn");
    const issnMatch = (issnEl?.getAttribute("title") || txt).match(/\b\d{4}-\d{3}[\dX]\b/i);
    const issn = issnMatch ? issnMatch[0].toUpperCase() : "";

    const isSw = /programa de computador|software/i.test(txt) && /registro|inpi|plataforma/i.test(txt);
    const isPat = /patente|dep[oó]sito.*inpi|BR10\d+|BR20\d+/i.test(txt);
    const regMatch = txt.match(/\b(BR\s*\d{2}\s*\d{4}\s*\d{6}[-\s]*\d?|PI\s*\d+|BR51\d+)\b/i);

    if (el.classList.contains("artigo-completo") || doi || issn) {
      records.push(
        baseRecord(opts, {
          id: `LATTES-HTML-ART-${Date.now()}-${idx}`,
          ano,
          tipo: "BIBLIOGRÁFICA",
          subtipo: "ARTIGO EM PERIÓDICO",
          titulo: txt.slice(0, 220),
          issn,
          doi,
        })
      );
    } else if (isSw || isPat) {
      records.push(
        baseRecord(opts, {
          id: `LATTES-HTML-PTT-${Date.now()}-${idx}`,
          ano,
          tipo: "TÉCNICA",
          subtipo: isPat ? "PATENTE" : "DESENVOLVIMENTO DE APLICATIVO",
          titulo: txt.slice(0, 220),
          is_software: isSw,
          is_patente: isPat,
          registro_software: Boolean(regMatch),
          codigo_registro: regMatch ? regMatch[1].replace(/\s+/g, "") : "",
        })
      );
    }
  });

  return { nomeDocente, records };
}

export async function parseLattesFile(file, options) {
  const { minYear = 2025 } = options;
  const buffer = await file.arrayBuffer();
  let text = new TextDecoder("iso-8859-1").decode(buffer);
  if (text.includes('encoding="UTF-8"') || text.includes("encoding='UTF-8'") || text.includes("charset=utf-8") || text.includes("charset=UTF-8")) {
    text = new TextDecoder("utf-8").decode(buffer);
  }

  // Suporte a HTML publico salvo do Lattes
  if (/\.html?$/i.test(file.name) || text.trim().toLowerCase().startsWith("<!doctype html") || text.trim().toLowerCase().startsWith("<html")) {
    return parsePublicLattesHtml(text, file.name, options);
  }

  const parser = new DOMParser();
  const doc = parser.parseFromString(text, "text/xml");
  if (doc.querySelector("parsererror")) {
    throw new Error(`Arquivo inválido: ${file.name}. Use .xml oficial do Lattes ou .html salvo da página pública.`);
  }

  const dadosGerais = doc.querySelector("DADOS-GERAIS");
  const nomeDocente = (dadosGerais?.getAttribute("NOME-COMPLETO") || file.name.replace(/\.xml$/i, "")).toUpperCase();
  const records = [];
  const opts = { ...options, nomeDocente, fonte: "LATTES_XML_LOCAL" };
  const stamp = Date.now();

  const extractAutores = (node) =>
    Array.from(node.querySelectorAll("AUTORES"))
      .map((a) => a.getAttribute("NOME-COMPLETO-DO-AUTOR") || a.getAttribute("NOME-PARA-CITACAO") || "")
      .filter(Boolean);

  // 1. Artigos publicados + Aceitos para publicacao
  doc.querySelectorAll("ARTIGO-PUBLICADO, ARTIGO-ACEITO-PARA-PUBLICACAO").forEach((el, idx) => {
    const db = el.querySelector("DADOS-BASICOS-DO-ARTIGO");
    const det = el.querySelector("DETALHAMENTO-DO-ARTIGO");
    const ano = parseInt(db?.getAttribute("ANO-DO-ARTIGO") || "0", 10);
    if (ano < minYear) return;
    const titulo = db?.getAttribute("TITULO-DO-ARTIGO") || "";
    if (!titulo) return;
    records.push(
      baseRecord(opts, {
        id: `LATTES-ART-${stamp}-${idx}`,
        ano,
        tipo: "BIBLIOGRÁFICA",
        subtipo: "ARTIGO EM PERIÓDICO",
        titulo,
        veiculo: det?.getAttribute("TITULO-DO-PERIODICO-OU-REVISTA") || "",
        issn: det?.getAttribute("ISSN") || "",
        doi: normDoi(db?.getAttribute("DOI") || ""),
        url: db?.getAttribute("HOME-PAGE-DO-TRABALHO") || "",
        idioma: db?.getAttribute("IDIOMA") || "",
        autores: extractAutores(el),
      })
    );
  });

  // 2. Softwares (Com ou sem registro INPI)
  doc.querySelectorAll("SOFTWARE").forEach((el, idx) => {
    const db = el.querySelector("DADOS-BASICOS-DO-SOFTWARE");
    const det = el.querySelector("DETALHAMENTO-DO-SOFTWARE");
    const reg = el.querySelector("REGISTRO-OU-PATENTE");
    const ano = parseInt(db?.getAttribute("ANO") || "0", 10);
    if (ano < minYear) return;
    const titulo = db?.getAttribute("TITULO-DO-SOFTWARE") || "";
    if (!titulo) return;
    const codReg = reg?.getAttribute("CODIGO-DO-REGISTRO-OU-PATENTE") || "";
    records.push(
      baseRecord(opts, {
        id: `LATTES-SW-${stamp}-${idx}`,
        ano,
        tipo: "TÉCNICA",
        subtipo: "DESENVOLVIMENTO DE APLICATIVO",
        titulo,
        veiculo: det?.getAttribute("PLATAFORMA") || det?.getAttribute("FINALIDADE") || "Software (Lattes)",
        doi: normDoi(db?.getAttribute("DOI") || ""),
        url: db?.getAttribute("HOME-PAGE-DO-TRABALHO") || "",
        idioma: db?.getAttribute("IDIOMA") || "",
        is_software: true,
        registro_software: Boolean(codReg),
        codigo_registro: codReg,
        ptt_qualidade: reg?.getAttribute("INSTITUICAO-DEPOSITO-REGISTRO") || det?.getAttribute("FINALIDADE") || "",
        autores: extractAutores(el),
      })
    );
  });

  // 3. Patentes
  doc.querySelectorAll("PATENTE").forEach((el, idx) => {
    const db = el.querySelector("DADOS-BASICOS-DA-PATENTE");
    const reg = el.querySelector("REGISTRO-OU-PATENTE");
    const ano = parseInt(db?.getAttribute("ANO-DESENVOLVIMENTO") || "0", 10);
    if (ano < minYear) return;
    const titulo = db?.getAttribute("TITULO") || "";
    if (!titulo) return;
    const codReg = reg?.getAttribute("CODIGO-DO-REGISTRO-OU-PATENTE") || "";
    records.push(
      baseRecord(opts, {
        id: `LATTES-PAT-${stamp}-${idx}`,
        ano,
        tipo: "TÉCNICA",
        subtipo: "PATENTE",
        titulo,
        veiculo: reg?.getAttribute("INSTITUICAO-DEPOSITO-REGISTRO") || "Patente (Lattes)",
        idioma: "PT",
        is_patente: true,
        registro_software: Boolean(codReg),
        codigo_registro: codReg,
        ptt_qualidade: reg?.getAttribute("TITULO-PATENTE") || "",
        autores: extractAutores(el),
      })
    );
  });

  // 4. Livros e Capitulos
  doc.querySelectorAll("LIVRO-PUBLICADO-OU-ORGANIZADO, CAPITULO-DE-LIVRO-PUBLICADO").forEach((el, idx) => {
    const isCap = el.tagName === "CAPITULO-DE-LIVRO-PUBLICADO";
    const db = el.querySelector(isCap ? "DADOS-BASICOS-DO-CAPITULO" : "DADOS-BASICOS-DO-LIVRO");
    const det = el.querySelector(isCap ? "DETALHAMENTO-DO-CAPITULO" : "DETALHAMENTO-DO-LIVRO");
    const ano = parseInt(db?.getAttribute("ANO") || "0", 10);
    if (ano < minYear) return;
    const titulo = db?.getAttribute(isCap ? "TITULO-DO-CAPITULO-DO-LIVRO" : "TITULO-DO-LIVRO") || "";
    if (!titulo) return;
    records.push(
      baseRecord(opts, {
        id: `LATTES-LIV-${stamp}-${idx}`,
        ano,
        tipo: "BIBLIOGRÁFICA",
        subtipo: "LIVRO",
        titulo,
        veiculo: det?.getAttribute("NOME-DA-EDITORA") || det?.getAttribute("TITULO-DO-LIVRO") || "",
        issn: det?.getAttribute("ISBN") || "",
        doi: normDoi(db?.getAttribute("DOI") || ""),
        idioma: db?.getAttribute("IDIOMA") || "",
        autores: extractAutores(el),
      })
    );
  });

  // 5. Trabalhos em Eventos (Anais)
  doc.querySelectorAll("TRABALHO-EM-EVENTOS").forEach((el, idx) => {
    const db = el.querySelector("DADOS-BASICOS-DO-TRABALHO");
    const det = el.querySelector("DETALHAMENTO-DO-TRABALHO");
    const ano = parseInt(db?.getAttribute("ANO-DO-TRABALHO") || "0", 10);
    if (ano < minYear) return;
    const titulo = db?.getAttribute("TITULO-DO-TRABALHO") || "";
    if (!titulo) return;
    records.push(
      baseRecord(opts, {
        id: `LATTES-ANAIS-${stamp}-${idx}`,
        ano,
        tipo: "BIBLIOGRÁFICA",
        subtipo: "TRABALHO EM ANAIS",
        titulo,
        veiculo: det?.getAttribute("NOME-DO-EVENTO") || det?.getAttribute("TITULO-DOS-ANAIS-OU-PROCEEDINGS") || "",
        issn: det?.getAttribute("ISBN") || "",
        doi: normDoi(db?.getAttribute("DOI") || ""),
        idioma: db?.getAttribute("IDIOMA") || "",
        autores: extractAutores(el),
      })
    );
  });

  // 6. Demais Producoes Tecnicas / PTT (Produtos, Processos, Relatorios, Cursos, Material Didatico, Eventos)
  const pttSelectors = [
    { tag: "PRODUTO-TECNOLOGICO", db: "DADOS-BASICOS-DO-PRODUTO-TECNOLOGICO", title: "TITULO-DO-PRODUTO", sub: "DESENVOLVIMENTO DE PRODUTO" },
    { tag: "PROCESSO-OU-TECNICA", db: "DADOS-BASICOS-DO-PROCESSOS-OU-TECNICAS", title: "TITULO-DO-PROCESSO", sub: "DESENVOLVIMENTO DE TÉCNICA" },
    { tag: "TRABALHO-TECNICO", db: "DADOS-BASICOS-DO-TRABALHO-TECNICO", title: "TITULO-DO-TRABALHO-TECNICO", sub: "SERVIÇOS TÉCNICOS" },
    { tag: "DESENVOLVIMENTO-DE-MATERIAL-DIDATICO-OU-INSTRUCIONAL", db: "DADOS-BASICOS-DO-MATERIAL-DIDATICO-OU-INSTRUCIONAL", title: "TITULO", sub: "DESENVOLVIMENTO DE MATERIAL DIDÁTICO E INSTRUCIONAL" },
    { tag: "ORGANIZACAO-DE-EVENTO", db: "DADOS-BASICOS-DA-ORGANIZACAO-DE-EVENTO", title: "TITULO", sub: "ORGANIZAÇÃO DE EVENTO" },
    { tag: "CURSO-DE-CURTA-DURACAO-MINISTRADO", db: "DADOS-BASICOS-DE-CURSOS-DE-CURTA-DURACAO-MINISTRADO", title: "TITULO", sub: "CURSO DE CURTA DURAÇÃO" },
    { tag: "APRESENTACAO-DE-TRABALHO", db: "DADOS-BASICOS-DA-APRESENTACAO-DE-TRABALHO", title: "TITULO", sub: "APRESENTAÇÃO DE TRABALHO" },
  ];

  pttSelectors.forEach((cfg) => {
    doc.querySelectorAll(cfg.tag).forEach((el, idx) => {
      const db = el.querySelector(cfg.db);
      const ano = parseInt(db?.getAttribute("ANO") || "0", 10);
      if (ano < minYear) return;
      const titulo = db?.getAttribute(cfg.title) || db?.getAttribute("TITULO") || "";
      if (!titulo) return;
      records.push(
        baseRecord(opts, {
          id: `LATTES-PTT-${cfg.tag}-${stamp}-${idx}`,
          ano,
          tipo: "TÉCNICA",
          subtipo: cfg.sub,
          titulo,
          veiculo: db?.getAttribute("NATUREZA") || cfg.sub,
          idioma: db?.getAttribute("IDIOMA") || "PT",
          autores: extractAutores(el),
        })
      );
    });
  });

  return { nomeDocente, records };
}

// Mantem compatibilidade com import antigo
export const parseLattesXmlFile = parseLattesFile;

export async function enrichRecordsWithOpenAlexIssn(records) {
  const issns = Array.from(
    new Set(
      records
        .filter((r) => (r.subtipo || "").includes("ARTIGO") && r.issn && (!r.estrato || r.estrato === "NC"))
        .map((r) => r.issn.replace(/[^0-9Xx]/g, "").toUpperCase())
        .filter((s) => s.length === 8)
    )
  );
  if (!issns.length) return 0;

  const cache = {};
  await Promise.all(
    issns.slice(0, 40).map(async (raw) => {
      const formatted = `${raw.slice(0, 4)}-${raw.slice(4)}`;
      try {
        const res = await fetch(`https://api.openalex.org/sources/issn:${formatted}?select=display_name,is_oa,is_in_doaj,summary_stats`);
        if (!res.ok) return;
        const data = await res.json();
        const stats = data.summary_stats || {};
        cache[raw] = {
          estrato: estimateStratumProc1(stats.h_index, stats["2yr_mean_citedness"], Boolean(data.is_in_doaj)),
          h_index: stats.h_index ?? null,
          is_oa: Boolean(data.is_oa),
          source_name: data.display_name || "",
        };
      } catch {
        // silently ignore network hiccup
      }
    })
  );

  let updated = 0;
  for (const r of records) {
    const clean = (r.issn || "").replace(/[^0-9Xx]/g, "").toUpperCase();
    if (cache[clean]) {
      r.estrato = cache[clean].estrato;
      r.h_index_veiculo = cache[clean].h_index;
      r.acesso_aberto = cache[clean].is_oa;
      if (!r.veiculo && cache[clean].source_name) r.veiculo = cache[clean].source_name;
      updated += 1;
    }
  }
  return updated;
}

export function deduplicateIncoming(existing, incoming) {
  const existingDois = new Set(existing.map((r) => r.doi).filter(Boolean));
  const existingKeys = new Set(existing.map((r) => `${r.cd_programa}|${normText(r.titulo)}`));
  const added = [];
  for (const rec of incoming) {
    const key = `${rec.cd_programa}|${normText(rec.titulo)}`;
    if ((rec.doi && existingDois.has(rec.doi)) || existingKeys.has(key)) {
      continue;
    }
    added.push(rec);
    existingKeys.add(key);
    if (rec.doi) existingDois.add(rec.doi);
  }
  return added;
}
