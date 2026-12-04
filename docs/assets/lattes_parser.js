/**
 * Importador 100% local (client-side) de arquivos XML do Curriculo Lattes.
 * Nenhum dado sai do navegador do coordenador (conformidade LGPD + Custo Zero).
 *
 * Extrai artigos, livros, capitulos, trabalhos em anais, REGISTROS DE SOFTWARE e PATENTES
 * (especialmente uteis para complementar 2025-2026 com producoes tecnicas e nacionais sem DOI).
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

export async function parseLattesXmlFile(file, options) {
  const { cdPrograma, programaShort, linhaPesquisa, minYear = 2025, isLinhaFoco = true } = options;
  const buffer = await file.arrayBuffer();
  // Lattes XML normalmente e ISO-8859-1 (latin-1)
  let xmlText = new TextDecoder("iso-8859-1").decode(buffer);
  if (xmlText.includes('encoding="UTF-8"') || xmlText.includes("encoding='UTF-8'")) {
    xmlText = new TextDecoder("utf-8").decode(buffer);
  }

  const parser = new DOMParser();
  const doc = parser.parseFromString(xmlText, "text/xml");
  if (doc.querySelector("parsererror")) {
    throw new Error(`Arquivo XML inválido: ${file.name}`);
  }

  const dadosGerais = doc.querySelector("DADOS-GERAIS");
  const nomeDocente = (dadosGerais?.getAttribute("NOME-COMPLETO") || file.name.replace(/\.xml$/i, "")).toUpperCase();
  const records = [];

  const extractAutores = (node) =>
    Array.from(node.querySelectorAll("AUTORES"))
      .map((a) => a.getAttribute("NOME-COMPLETO-DO-AUTOR") || a.getAttribute("NOME-PARA-CITACAO") || "")
      .filter(Boolean);

  // 1. Artigos publicados
  doc.querySelectorAll("ARTIGO-PUBLICADO").forEach((el, idx) => {
    const db = el.querySelector("DADOS-BASICOS-DO-ARTIGO");
    const det = el.querySelector("DETALHAMENTO-DO-ARTIGO");
    const ano = parseInt(db?.getAttribute("ANO-DO-ARTIGO") || "0", 10);
    if (ano < minYear) return;
    const titulo = db?.getAttribute("TITULO-DO-ARTIGO") || "";
    if (!titulo) return;
    records.push({
      id: `LATTES-ART-${Date.now()}-${idx}`,
      ano,
      cd_programa: cdPrograma,
      programa_short: programaShort,
      linha_pesquisa: linhaPesquisa,
      linha_origem: "LATTES_LOCAL",
      projeto: "",
      tipo: "BIBLIOGRÁFICA",
      subtipo: "ARTIGO EM PERIÓDICO",
      titulo,
      veiculo: det?.getAttribute("TITULO-DO-PERIODICO-OU-REVISTA") || "",
      issn: det?.getAttribute("ISSN") || "",
      doi: normDoi(db?.getAttribute("DOI") || ""),
      url: db?.getAttribute("HOME-PAGE-DO-TRABALHO") || "",
      idioma: db?.getAttribute("IDIOMA") || "",
      estrato: "NC",
      citacoes: 0,
      acesso_aberto: false,
      is_software: false,
      is_patente: false,
      registro_software: false,
      codigo_registro: "",
      ptt_qualidade: "",
      transf_tecnologica: false,
      glosa: false,
      fonte: "LATTES_XML_LOCAL",
      autores: extractAutores(el),
      docentes: [nomeDocente],
      docente_ids: [],
      polos_ies: ["UFT"],
      tem_discente_ou_egresso: false,
      is_docente_foco: nomeDocente.includes("HORLLYS") || nomeDocente.includes("SOLANGE"),
      is_linha_foco: isLinhaFoco,
      pontos_capes: 0,
    });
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
    records.push({
      id: `LATTES-SW-${Date.now()}-${idx}`,
      ano,
      cd_programa: cdPrograma,
      programa_short: programaShort,
      linha_pesquisa: linhaPesquisa,
      linha_origem: "LATTES_LOCAL",
      projeto: "",
      tipo: "TÉCNICA",
      subtipo: "DESENVOLVIMENTO DE APLICATIVO",
      titulo,
      veiculo: det?.getAttribute("PLATAFORMA") || det?.getAttribute("FINALIDADE") || "Software (Lattes)",
      issn: "",
      doi: normDoi(db?.getAttribute("DOI") || ""),
      url: db?.getAttribute("HOME-PAGE-DO-TRABALHO") || "",
      idioma: db?.getAttribute("IDIOMA") || "",
      estrato: "NC",
      citacoes: 0,
      acesso_aberto: false,
      is_software: true,
      is_patente: false,
      registro_software: Boolean(codReg),
      codigo_registro: codReg,
      ptt_qualidade: reg?.getAttribute("INSTITUICAO-DEPOSITO-REGISTRO") || det?.getAttribute("FINALIDADE") || "",
      transf_tecnologica: false,
      glosa: false,
      fonte: "LATTES_XML_LOCAL",
      autores: extractAutores(el),
      docentes: [nomeDocente],
      docente_ids: [],
      polos_ies: ["UFT"],
      tem_discente_ou_egresso: false,
      is_docente_foco: nomeDocente.includes("HORLLYS") || nomeDocente.includes("SOLANGE"),
      is_linha_foco: isLinhaFoco,
      pontos_capes: 0,
    });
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
    records.push({
      id: `LATTES-PAT-${Date.now()}-${idx}`,
      ano,
      cd_programa: cdPrograma,
      programa_short: programaShort,
      linha_pesquisa: linhaPesquisa,
      linha_origem: "LATTES_LOCAL",
      projeto: "",
      tipo: "TÉCNICA",
      subtipo: "PATENTE",
      titulo,
      veiculo: reg?.getAttribute("INSTITUICAO-DEPOSITO-REGISTRO") || "Patente (Lattes)",
      issn: "",
      doi: "",
      url: "",
      idioma: "PT",
      estrato: "NC",
      citacoes: 0,
      acesso_aberto: false,
      is_software: false,
      is_patente: true,
      registro_software: true,
      codigo_registro: codReg,
      ptt_qualidade: reg?.getAttribute("TITULO-PATENTE") || "",
      transf_tecnologica: false,
      glosa: false,
      fonte: "LATTES_XML_LOCAL",
      autores: extractAutores(el),
      docentes: [nomeDocente],
      docente_ids: [],
      polos_ies: ["UFT"],
      tem_discente_ou_egresso: false,
      is_docente_foco: nomeDocente.includes("HORLLYS") || nomeDocente.includes("SOLANGE"),
      is_linha_foco: isLinhaFoco,
      pontos_capes: 0,
    });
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
    records.push({
      id: `LATTES-LIV-${Date.now()}-${idx}`,
      ano,
      cd_programa: cdPrograma,
      programa_short: programaShort,
      linha_pesquisa: linhaPesquisa,
      linha_origem: "LATTES_LOCAL",
      projeto: "",
      tipo: "BIBLIOGRÁFICA",
      subtipo: "LIVRO",
      titulo,
      veiculo: det?.getAttribute("NOME-DA-EDITORA") || det?.getAttribute("TITULO-DO-LIVRO") || "",
      issn: det?.getAttribute("ISBN") || "",
      doi: normDoi(db?.getAttribute("DOI") || ""),
      url: "",
      idioma: db?.getAttribute("IDIOMA") || "",
      estrato: "NC",
      citacoes: 0,
      acesso_aberto: false,
      is_software: false,
      is_patente: false,
      registro_software: false,
      codigo_registro: "",
      ptt_qualidade: "",
      transf_tecnologica: false,
      glosa: false,
      fonte: "LATTES_XML_LOCAL",
      autores: extractAutores(el),
      docentes: [nomeDocente],
      docente_ids: [],
      polos_ies: ["UFT"],
      tem_discente_ou_egresso: false,
      is_docente_foco: nomeDocente.includes("HORLLYS") || nomeDocente.includes("SOLANGE"),
      is_linha_foco: isLinhaFoco,
      pontos_capes: 0,
    });
  });

  return { nomeDocente, records, normText };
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
