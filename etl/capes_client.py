"""
Cliente para o portal Dados Abertos da CAPES (API CKAN v3).

Importante:
- A API `datastore_search` da CAPES trunca recursos em 3.000 linhas (amostra).
- Por isso, usamos a API CKAN apenas para descoberta dinamica dos metadados e URLs
  dos arquivos CSV integrais mais recentes (incluindo deteccao automatica de ciclos
  futuros como 2025-2028) e fazemos streaming seletivo em blocos de 1 MB com
  pre-filtro em C (`in bytes`) — memoria constante e velocidade limitada apenas pela rede.
"""

from __future__ import annotations

import csv
import time
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Set

import requests

CAPES_CKAN_BASE = "https://dadosabertos.capes.gov.br/api/3/action"
DEFAULT_HEADERS = {
    "User-Agent": "PPG-BI-CAPES-OpenSource/1.0 (https://github.com)"
}


class CapesClient:
    def __init__(self, timeout: int = 90, max_retries: int = 4):
        self.timeout = timeout
        self.max_retries = max_retries

    def _new_session(self) -> requests.Session:
        s = requests.Session()
        s.headers.update(DEFAULT_HEADERS)
        return s

    def _get_json(self, endpoint: str, params: Optional[dict] = None) -> dict:
        url = f"{CAPES_CKAN_BASE}/{endpoint}"
        last_err = None
        for attempt in range(1, max(self.max_retries, 6) + 1):
            try:
                with self._new_session() as sess:
                    resp = sess.get(url, params=params, timeout=self.timeout)
                    resp.raise_for_status()
                    payload = resp.json()
                    if not payload.get("success"):
                        raise RuntimeError(f"CKAN error on {endpoint}: {payload}")
                    return payload["result"]
            except Exception as exc:
                last_err = exc
                if attempt < max(self.max_retries, 6):
                    time.sleep(min(4 * attempt, 20))
        raise RuntimeError(f"Falha ao consultar CAPES CKAN ({url}): {last_err}")

    def search_packages(self, query: str = "", rows: int = 100) -> List[dict]:
        res = self._get_json(
            "package_search",
            params={"q": query, "rows": rows, "sort": "metadata_modified desc"},
        )
        return res.get("results", [])

    def get_package(self, slug: str) -> dict:
        return self._get_json("package_show", params={"id": slug})

    def get_csv_resources(
        self,
        slug: str,
        name_contains: Optional[Sequence[str]] = None,
        exclude_contains: Optional[Sequence[str]] = None,
    ) -> List[dict]:
        pkg = self.get_package(slug)
        out = []
        for r in pkg.get("resources", []):
            if (r.get("format") or "").upper() != "CSV":
                continue
            name = (r.get("name") or "").upper()
            if name_contains and not any(k.upper() in name for k in name_contains):
                continue
            if exclude_contains and any(k.upper() in name for k in exclude_contains):
                continue
            out.append(
                {
                    "id": r.get("id"),
                    "name": r.get("name"),
                    "url": r.get("url"),
                    "last_modified": r.get("last_modified") or pkg.get("metadata_modified"),
                    "package_title": pkg.get("title"),
                }
            )
        return out

    def detect_latest_cycle_slugs(self) -> Dict[str, str]:
        """
        Descobre automaticamente os slugs mais recentes dos datasets de
        Avaliacao da Pos-Graduacao Stricto Sensu (ex: 2021-2024 hoje,
        migrando automaticamente quando a CAPES publicar 2025-2028).
        """
        try:
            pkgs = self.search_packages(query="pos-graduacao stricto sensu", rows=100)
        except Exception:
            pkgs = []

        def pick(match_fn: Callable[[str], bool], fallback: str) -> str:
            candidates = []
            for p in pkgs:
                slug = p.get("name", "")
                title = (p.get("title") or "").lower()
                if match_fn(title):
                    candidates.append((title[:15], p.get("metadata_modified", ""), slug))
            if not candidates:
                return fallback
            candidates.sort(reverse=True)
            return candidates[0][2]

        return {
            "programas": pick(
                lambda t: "programas da pós-graduação" in t,
                "2021-a-2024-programas-da-pos-graduacao-stricto-sensu-no-brasil",
            ),
            "docentes": pick(
                lambda t: "docentes da pós-graduação" in t,
                "2021-a-2024-docentes-da-pos-graduacao-stricto-sensu-no-brasil",
            ),
            "discentes": pick(
                lambda t: "discentes da pós-graduação" in t,
                "2021-a-2024-discentes-da-pos-graduacao-stricto-sensu-do-brasil",
            ),
            "projetos": pick(
                lambda t: "projetos dos programas de pós-graduação" in t
                and "membros" not in t
                and "financiadores" not in t,
                "2021-a-2024-projetos-dos-programas-de-pos-graduacao-stricto-sensu-no-brasil",
            ),
            "membros": pick(
                lambda t: "membros de projetos dos programas" in t,
                "2021-a-2024-membros-de-projetos-dos-programas-de-pos-graduacao-stricto-sensu-no-brasil",
            ),
            "producao": pick(
                lambda t: "produção intelectual de programas" in t
                and "detalhes" not in t
                and "autor" not in t,
                "2021-a-2024-producao-intelectual-de-pos-graduacao-stricto-sensu-no-brasil",
            ),
            "autor": pick(
                lambda t: "autor da produção intelectual" in t,
                "2021-a-2024-autor-da-producao-intelectual-de-programas-de-pos-graduacao-stricto-sensu-no-brasil",
            ),
            "detalhe_bib": pick(
                lambda t: "detalhes da produção intelectual bibliográfica" in t,
                "2021-a-2024-detalhes-da-producao-intelectual-bibliografica-de-programas-de-pos-graduacao",
            ),
            "detalhe_tec": pick(
                lambda t: "detalhes da produção intelectual técnica" in t,
                "2021-a-2024-detalhes-da-producao-intelectual-tecnica-de-programas-de-pos-graduacao-stricto-sensu",
            ),
        }

    def stream_csv_filtered(
        self,
        url: str,
        filter_col: str,
        allowed_values: Set[str],
        encoding: str = "latin-1",
    ) -> Iterator[Dict[str, str]]:
        """
        Faz streaming do CSV integral em blocos de 1 MB (thread-safe).
        Primeiro descarta blocos inteiros que nao contenham nenhum token alvo
        usando busca em C (`tok in block`), depois filtra apenas as linhas candidatas.
        """
        if not allowed_values:
            return

        fast_tokens = [v.encode(encoding, errors="ignore") for v in allowed_values]
        last_err = None

        for attempt in range(1, self.max_retries + 1):
            try:
                with self._new_session() as sess:
                    with sess.get(url, stream=True, timeout=(30, 120)) as resp:
                        resp.raise_for_status()
                        header: Optional[List[str]] = None
                        buf = b""

                        for chunk in resp.iter_content(chunk_size=1048576):
                            if not chunk:
                                continue
                            buf += chunk

                            if header is None:
                                nl = buf.find(b"\n")
                                if nl == -1:
                                    continue
                                header_raw = buf[:nl].rstrip(b"\r")
                                buf = buf[nl + 1 :]
                                header_str = header_raw.decode(encoding, errors="replace").lstrip("\ufeff")
                                header = [h.strip() for h in next(csv.reader([header_str], delimiter=";"))]

                            # Se nenhum token existe no bloco inteiro, descarta todas as linhas completas
                            # mantendo apenas o ultimo trecho incompleto apos o ultimo \n
                            if not any(tok in buf for tok in fast_tokens):
                                last_nl = buf.rfind(b"\n")
                                if last_nl != -1:
                                    buf = buf[last_nl + 1 :]
                                continue

                            last_nl = buf.rfind(b"\n")
                            if last_nl == -1:
                                continue
                            complete = buf[:last_nl]
                            buf = buf[last_nl + 1 :]

                            for raw_line in complete.split(b"\n"):
                                if not any(tok in raw_line for tok in fast_tokens):
                                    continue
                                line_str = raw_line.rstrip(b"\r").decode(encoding, errors="replace")
                                try:
                                    cols = next(csv.reader([line_str], delimiter=";"))
                                except csv.Error:
                                    continue
                                if len(cols) < len(header):
                                    cols.extend([""] * (len(header) - len(cols)))
                                row = dict(zip(header, cols))
                                if (row.get(filter_col) or "").strip() in allowed_values:
                                    yield row

                        # Ultima linha residual sem \n no fim do arquivo
                        if header and buf and any(tok in buf for tok in fast_tokens):
                            line_str = buf.rstrip(b"\r").decode(encoding, errors="replace")
                            try:
                                cols = next(csv.reader([line_str], delimiter=";"))
                                if len(cols) < len(header):
                                    cols.extend([""] * (len(header) - len(cols)))
                                row = dict(zip(header, cols))
                                if (row.get(filter_col) or "").strip() in allowed_values:
                                    yield row
                            except csv.Error:
                                pass
                return
            except Exception as exc:
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(2 * attempt)
        raise RuntimeError(f"Erro ao ler CSV CAPES ({url}): {last_err}")
