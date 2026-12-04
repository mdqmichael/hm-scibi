/**
 * Modulo de exportacao dinamica (100% client-side) em Excel (.xlsx multi-abas) e CSV (UTF-8 BOM PT-BR)
 * respeitando TODOS os filtros e pesos CAPES ativos no painel BI.
 */

function escapeCsvCell(val) {
  const s = val === null || val === undefined ? "" : String(val);
  if (/[;"\n\r]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

export function exportFilteredCsv(records, filenamePrefix = "hm_scibi_relatorio") {
  const headers = [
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
    "Periodico / Veiculo",
    "ISSN / ISBN",
    "DOI",
    "Estrato Est. (Proc. 1)",
    "Citacoes",
    "Acesso Aberto",
    "Docentes",
    "Todos Autores",
    "Coautoria Discente/Egresso",
    "Registro Software/Patente",
    "Codigo Registro",
    "Fonte",
    "Pontos CAPES",
  ];

  const rows = records.map((r) => [
    r.ano,
    r.programa_short,
    r.cd_programa,
    (r.polos_ies || []).join("; "),
    r.linha_pesquisa,
    r.is_linha_foco ? "SIM" : "NAO",
    r.projeto || "",
    r.tipo,
    r.subtipo,
    r.titulo,
    r.veiculo || "",
    r.issn || "",
    r.doi || "",
    r.estrato || "NC",
    r.citacoes || 0,
    r.acesso_aberto ? "SIM" : "NAO",
    (r.docentes || []).join("; "),
    (r.autores || []).join("; "),
    r.tem_discente_ou_egresso ? "SIM" : "NAO",
    r.registro_software ? "SIM" : "NAO",
    r.codigo_registro || "",
    r.fonte,
    r.pontos_capes || 0,
  ]);

  const lines = [headers.map(escapeCsvCell).join(";"), ...rows.map((r) => r.map(escapeCsvCell).join(";"))];
  const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  const stamp = new Date().toISOString().slice(0, 10);
  a.href = url;
  a.download = `${filenamePrefix}_${stamp}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function exportFilteredExcel({ records, linhasResumo, docentesResumo, discentesResumo = [], activeFiltersLabel, meta }) {
  if (typeof window.XLSX === "undefined") {
    alert("Biblioteca Excel (SheetJS) ainda carregando. Tente novamente em instantes ou use Exportar CSV.");
    return;
  }

  const XLSX = window.XLSX;
  const wb = XLSX.utils.book_new();

  // Aba 1: Resumo Gerencial
  const totalPts = records.reduce((s, r) => s + (r.pontos_capes || 0), 0);
  const artigos = records.filter((r) => (r.subtipo || "").toUpperCase().includes("ARTIGO"));
  const softwares = records.filter((r) => r.is_software);
  const patentes = records.filter((r) => r.is_patente);
  const rt2526 = records.filter((r) => Number(r.ano) >= 2025);
  const comDisc = records.filter((r) => r.tem_discente_ou_egresso);

  const resumoSheet = XLSX.utils.aoa_to_sheet([
    ["HM·SciBI — Scientific Business Intelligence • Relatório Gerencial CAPES"],
    ["Data de Exportação", new Date().toLocaleString("pt-BR")],
    ["Última Atualização do ETL", meta?.generated_at || ""],
    ["Filtro Aplicado", activeFiltersLabel || "Personalizado"],
    [],
    ["Indicador", "Valor"],
    ["Total de Produções no Recorte", records.length],
    ["Pontuação CAPES Estimada Total", Number(totalPts.toFixed(2))],
    ["Artigos em Periódicos", artigos.length],
    ["Registros de Software / Aplicativos", softwares.length],
    ["Softwares com Registro/Depósito Formal", softwares.filter((s) => s.registro_software).length],
    ["Patentes", patentes.length],
    ["Produções Tempo Real (2025–2026)", rt2526.length],
    ["Produções com Discente/Egresso", comDisc.length],
    ["% Coautoria Discente/Egresso", records.length ? `${((comDisc.length / records.length) * 100).toFixed(1)}%` : "0%"],
  ]);
  resumoSheet["!cols"] = [{ wch: 38 }, { wch: 52 }];
  XLSX.utils.book_append_sheet(wb, resumoSheet, "Resumo_Gerencial");

  // Aba 2: Por Linha de Pesquisa
  const lpData = linhasResumo.map((l) => ({
    Programa: l.programa_short,
    "Linha de Pesquisa": l.linha_pesquisa,
    "Linha Foco": l.is_linha_foco ? "SIM" : "NAO",
    "Total Producoes": l.total,
    Artigos: l.artigos,
    Softwares: l.softwares,
    Patentes: l.patentes,
    Livros: l.livros,
    "2025-2026": l.rt2526,
    "Com Discente": l.comDiscente,
    "Pontos CAPES": Number(l.pontos.toFixed(2)),
  }));
  const wsLp = XLSX.utils.json_to_sheet(lpData.length ? lpData : [{ Info: "Sem registros no recorte" }]);
  wsLp["!cols"] = [{ wch: 24 }, { wch: 52 }, { wch: 12 }, { wch: 15 }, { wch: 10 }, { wch: 11 }, { wch: 10 }, { wch: 10 }, { wch: 12 }, { wch: 14 }, { wch: 14 }];
  XLSX.utils.book_append_sheet(wb, wsLp, "Linhas_de_Pesquisa");

  // Aba 3: Ranking Docente
  const docData = docentesResumo.map((d) => ({
    Docente: d.nome,
    Programa: d.programa_short,
    "IES / Polo": d.ies_polo,
    Categoria: d.categoria,
    "Total Producoes": d.total,
    Artigos: d.artigos,
    Softwares: d.softwares,
    Patentes: d.patentes,
    "2025-2026": d.rt2526,
    "Pontos CAPES": Number(d.pontos.toFixed(2)),
    Status_vs_Media: d.statusMedia,
  }));
  const wsDoc = XLSX.utils.json_to_sheet(docData.length ? docData : [{ Info: "Sem docentes no recorte" }]);
  wsDoc["!cols"] = [{ wch: 36 }, { wch: 24 }, { wch: 12 }, { wch: 14 }, { wch: 14 }, { wch: 10 }, { wch: 11 }, { wch: 10 }, { wch: 11 }, { wch: 14 }, { wch: 18 }];
  XLSX.utils.book_append_sheet(wb, wsDoc, "Ranking_Docentes");

  // Aba 3b: Discentes e Orientacoes
  if (discentesResumo.length) {
    const discData = discentesResumo.map((d) => ({
      Discente: d.nome,
      Programa: d.programa_short,
      "IES / Polo": d.ies_polo,
      Grau: d.grau,
      Situacao: d.situacao,
      "Ultimo Ano": d.ano_ultimo_registro,
      "Meses Titulacao": d.meses_titulacao ?? "",
      Orientador: d.orientador || "",
      "Tese / Dissertacao": d.titulo_tese || "",
    }));
    const wsDisc = XLSX.utils.json_to_sheet(discData);
    wsDisc["!cols"] = [{ wch: 36 }, { wch: 24 }, { wch: 12 }, { wch: 14 }, { wch: 16 }, { wch: 12 }, { wch: 16 }, { wch: 34 }, { wch: 50 }];
    XLSX.utils.book_append_sheet(wb, wsDisc, "Discentes_Orientacoes");
  }

  // Aba 4: Softwares e Patentes
  const pttData = records
    .filter((r) => r.is_software || r.is_patente)
    .map((r) => ({
      Ano: r.ano,
      Programa: r.programa_short,
      "Linha de Pesquisa": r.linha_pesquisa,
      Subtipo: r.subtipo,
      Titulo: r.titulo,
      "Docentes / Autores": (r.docentes?.length ? r.docentes : r.autores || []).join("; "),
      "Registro Formal": r.registro_software ? "SIM" : "NAO",
      "Codigo Registro": r.codigo_registro || "",
      "Plataforma / Finalidade": r.veiculo || "",
      "Inovacao / Complexidade": r.ptt_qualidade || "",
      "Transf. Tecnologica": r.transf_tecnologica ? "SIM" : "NAO",
      Fonte: r.fonte,
      "Pontos CAPES": r.pontos_capes || 0,
    }));
  const wsPtt = XLSX.utils.json_to_sheet(pttData.length ? pttData : [{ Info: "Nenhum software ou patente no filtro atual" }]);
  wsPtt["!cols"] = [{ wch: 8 }, { wch: 22 }, { wch: 44 }, { wch: 28 }, { wch: 52 }, { wch: 38 }, { wch: 15 }, { wch: 22 }, { wch: 28 }, { wch: 30 }, { wch: 18 }, { wch: 18 }, { wch: 14 }];
  XLSX.utils.book_append_sheet(wb, wsPtt, "Softwares_e_Patentes");

  // Aba 5: Base Filtrada Completa
  const baseData = records.map((r) => ({
    Ano: r.ano,
    Programa: r.programa_short,
    "Polos / IES": (r.polos_ies || []).join("; "),
    "Linha de Pesquisa": r.linha_pesquisa,
    "Origem Linha": r.linha_origem,
    Projeto: r.projeto || "",
    Tipo: r.tipo,
    Subtipo: r.subtipo,
    Titulo: r.titulo,
    "Periodico / Veiculo": r.veiculo || "",
    "ISSN / ISBN": r.issn || "",
    DOI: r.doi || "",
    "Estrato Est.": r.estrato || "NC",
    Citacoes: r.citacoes || 0,
    "Acesso Aberto": r.acesso_aberto ? "SIM" : "NAO",
    Docentes: (r.docentes || []).join("; "),
    "Coautoria Discente": r.tem_discente_ou_egresso ? "SIM" : "NAO",
    "Codigo Registro": r.codigo_registro || "",
    Fonte: r.fonte,
    "Pontos CAPES": r.pontos_capes || 0,
  }));
  const wsBase = XLSX.utils.json_to_sheet(baseData.length ? baseData : [{ Info: "Sem registros" }]);
  wsBase["!cols"] = [{ wch: 8 }, { wch: 24 }, { wch: 14 }, { wch: 44 }, { wch: 16 }, { wch: 35 }, { wch: 14 }, { wch: 26 }, { wch: 52 }, { wch: 34 }, { wch: 14 }, { wch: 28 }, { wch: 12 }, { wch: 10 }, { wch: 14 }, { wch: 38 }, { wch: 16 }, { wch: 20 }, { wch: 18 }, { wch: 14 }];
  XLSX.utils.book_append_sheet(wb, wsBase, "Base_Filtrada");

  const stamp = new Date().toISOString().slice(0, 10);
  XLSX.writeFile(wb, `hm_scibi_relatorio_${stamp}.xlsx`);
}
