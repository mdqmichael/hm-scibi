# HM·SciBI — Scientific Business Intelligence & Gestão de Pós-Graduação

[![GitHub Pages](https://img.shields.io/badge/GitHub%20Pages-Painel%20BI%20Gratuito-059669?style=for-the-badge)](./docs)
[![Python 3.9+](https://img.shields.io/badge/Python-ETL%20Streaming%20CAPES-0f2744?style=for-the-badge)](./etl)
[![Custo Zero](https://img.shields.io/badge/Infraestrutura-R%24%200%2C00%20(100%25%20Gratuito)-0284c7?style=for-the-badge)](#arquitetura-100-gratuita)

O **HM·SciBI** (*Horllys & Michael Scientific Business Intelligence*) é uma plataforma aberta e **100% gratuita** de inteligência acadêmica e gestão estratégica para Programas de Pós-Graduação *Stricto Sensu* (CAPES), inspirada em plataformas executivas como o *Stela Experta©*.

### Coordenações Monitoradas (Piloto UFT)
* **🧬 PPG-BIONORTE (Polo UFT)** (`12001015038P1` — Biodiversidade e Biotecnologia / Rede BIONORTE — Área: Biotecnologia, Nota 5) — *Coord. Polo UFT: Prof. Dr. Horllys Gomes Barreto* (15 docentes coordenados na UFT + benchmarking dos 208 docentes da rede amazônica).
* **🌱 PPGAD — Agroenergia Digital / Bioenergia (UFT)** (`16003012005P0` — Área: Ciências Agrárias I, Nota 3) — *Coordenação: Profa. Dra. Solange Aparecida Ságio* (27 docentes coordenados na UFT).

---

## Principais Recursos

* **Painel BI Executivo Interativo (Zero-Build no GitHub Pages):** 4 gráficos dinâmicos em **Apache ECharts** com filtro cruzado ao clicar nas barras, presets de 1 clique por Coordenação, Benchmarking Docente vs. Média do PPG (com alertas para docentes sem produção no período) e busca instantânea.
* **Máxima Precisão CAPES + Tempo Real 2025–2026:**
  * Extrai integralmente os CSVs oficiais de [Dados Abertos CAPES](https://dadosabertos.capes.gov.br/dataset/) (**2021–2024** — contornando o truncamento de 3.000 linhas da API DataStore) com detecção automática de novos ciclos (`2025–2028`).
  * Complementa em **tempo real (2025–2026)** via **OpenAlex + ORCID** (fonte aberta adotada no *Procedimento 1* CAPES 2025–2028 para estimativa de estratos **A1–A8**).
  * Inclui conector para **XML da RPI/INPI (Seção VII — Programas de Computador e Patentes)** e **Importador Local de XML Lattes no navegador** (100% client-side / conformidade LGPD).
* **Simulador de Pontuação CAPES ao Vivo:** Pesos editáveis por estrato (`A1–A8`), Softwares registrados/não registrados, Patentes, Livros, Anais e Bônus de Coautoria Discente.
* **Relatórios Gerenciais em 1 Clique:** Exportação dinâmica em **Excel (`.xlsx` multi-abas)**, **CSV (UTF-8 BOM padrão PT-BR)** e **Dossiê Técnico Executivo em PDF**.

---

## Arquitetura 100% Gratuita

| Camada | Tecnologia | Custo |
| :--- | :--- | :---: |
| **ETL & Integração** | Python (`etl/capes_client.py`, `openalex_client.py`, `inpi_client.py`, `build_dataset.py`) | **R\$ 0,00** |
| **Automação em Nuvem** | GitHub Actions (`.github/workflows/update-capes-bi.yml` — todo domingo 06:00 UTC + manual) | **R\$ 0,00** |
| **Painel BI Web** | HTML5 + Tailwind + Apache ECharts + SheetJS (`docs/`) no **GitHub Pages** | **R\$ 0,00** |
| **Relatórios & Dossiê** | Excel `.xlsx` (`openpyxl` / SheetJS) + CSV + PDF editorial (`etl/generate_pdf_report.py`) | **R\$ 0,00** |

---

## Como Executar Localmente (Apenas Python 3.9+)

```bash
pip install -r requirements.txt
python etl/build_dataset.py
python etl/generate_pdf_report.py
python -m http.server 8899 --directory docs
```

No Windows, basta dar clique duplo em `iniciar_painel.bat` (abrir o BI) ou `atualizar_dados.bat` (atualizar toda a base CAPES + OpenAlex + PDF).

---

## Como Expandir para Outros PPGs da UFT ou do Brasil

Basta incluir novos códigos `CD_PROGRAMA_IES` em [`config/programs.json`](config/programs.json) e disparar o workflow no GitHub Actions (ou rodar `python etl/build_dataset.py`).
