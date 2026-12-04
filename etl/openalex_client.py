"""
Cliente OpenAlex + ORCID para atualizacao em tempo real (2025-2026)
e enriquecimento de metricas bibliometricas (Procedimento 1 CAPES 2025-2028).

Uso 100% gratuito:
- Suporta variavel de ambiente OPENALEX_API_KEY (chave gratuita: US$ 1,00/dia = ~10.000 buscas filtradas).
- Consultas por DOI/ID unitario sao gratuitas.
- Cache em memoria para evitar chamadas redundantes de periodicos (sources).
"""

from __future__ import annotations

import os
import re
import time
import unicodedata
from typing import Dict, List, Optional, Tuple

import requests

OPENALEX_BASE = "https://api.openalex.org"
HEADERS = {
    "User-Agent": "PPG-BI-CAPES-OpenSource/1.0 (mailto:contato@ppg-bi-opensource.org)"
}


def normalize_text(value: str) -> str:
    if not value:
        return ""
    s = unicodedata.normalize("NFKD", value)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-zA-Z0-9\s]", " ", s).lower()
    return re.sub(r"\s+", " ", s).strip()


def normalize_doi(doi: str) -> str:
    if not doi:
        return ""
    d = doi.strip().lower()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d)
    return d.strip()


def estimate_capes_stratum_proc1(
    h_index: Optional[int],
    mean_citedness_2yr: Optional[float],
    is_in_doaj: bool = False,
) -> str:
    """
    Estimativa transparente do estrato CAPES (escala A1-A8 do Procedimento 1, 2025-2028)
    baseada em indicadores abertos do OpenAlex (2yr_mean_citedness ~ proxy do JIF/CiteScore
    e h-index do periodico). Nao substitui a divulgacao oficial final da area na CAPES,
    mas fornece monitoramento estrategico proativo semelhante ao Stela Experta.
    """
    c2 = float(mean_citedness_2yr or 0.0)
    hi = int(h_index or 0)

    if c2 >= 5.0 or hi >= 120:
        return "A1"
    if c2 >= 3.2 or hi >= 75:
        return "A2"
    if c2 >= 2.0 or hi >= 45:
        return "A3"
    if c2 >= 1.2 or hi >= 25:
        return "A4"
    if c2 >= 0.7 or hi >= 15:
        return "A5"
    if c2 >= 0.35 or hi >= 8:
        return "A6"
    if c2 > 0.10 or hi >= 3 or is_in_doaj:
        return "A7"
    if hi >= 1 or c2 > 0:
        return "A8"
    return "NC"


class OpenAlexClient:
    def __init__(self, api_key: Optional[str] = None, timeout: int = 25):
        self.api_key = api_key or os.environ.get("OPENALEX_API_KEY", "").strip()
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self._source_cache: Dict[str, dict] = {}

    def _get(self, path: str, params: Optional[dict] = None) -> Optional[dict]:
        url = f"{OPENALEX_BASE}/{path.lstrip('/')}"
        p = dict(params or {})
        if self.api_key:
            p["api_key"] = self.api_key
        for attempt in range(1, 4):
            try:
                resp = self.session.get(url, params=p, timeout=self.timeout)
                if resp.status_code == 404:
                    return None
                if resp.status_code == 429:
                    time.sleep(2 * attempt)
                    continue
                resp.raise_for_status()
                return resp.json()
            except Exception:
                if attempt == 3:
                    return None
                time.sleep(1.5 * attempt)
        return None

    def resolve_author(
        self,
        name: str,
        orcid: Optional[str] = None,
        openalex_id: Optional[str] = None,
        institution_hint: str = "Tocantins",
    ) -> Optional[dict]:
        """Resolve o autor no OpenAlex priorizando OpenAlex ID > ORCID > Nome + Instituicao."""
        if openalex_id:
            aid = openalex_id.replace("https://openalex.org/", "")
            data = self._get(f"authors/{aid}")
            if data:
                return data

        if orcid:
            clean_orcid = orcid.replace("https://orcid.org/", "").strip()
            data = self._get(f"authors/https://orcid.org/{clean_orcid}")
            if data:
                return data

        res = self._get("authors", params={"search": name, "per_page": 5})
        if not res or not res.get("results"):
            return None

        target_norm = normalize_text(name)
        hint_norm = normalize_text(institution_hint)
        best = None
        best_score = -1

        for cand in res["results"]:
            cand_name = normalize_text(cand.get("display_name", ""))
            insts = " ".join(
                normalize_text(i.get("display_name", ""))
                for i in (cand.get("last_known_institutions") or [])
            )
            score = 0
            if cand_name == target_norm:
                score += 10
            elif all(tok in cand_name for tok in target_norm.split()[:2]):
                score += 5
            if hint_norm and hint_norm in insts:
                score += 6
            if cand.get("orcid"):
                score += 1
            if score > best_score and score >= 8:
                best_score = score
                best = cand
        return best

    def get_source_metrics(self, source_id: str) -> dict:
        if not source_id:
            return {}
        sid = source_id.replace("https://openalex.org/", "")
        if sid in self._source_cache:
            return self._source_cache[sid]

        data = self._get(
            f"sources/{sid}",
            params={
                "select": "id,display_name,issn_l,issn,country_code,is_oa,is_in_doaj,type,summary_stats,works_count,cited_by_count"
            },
        )
        if not data:
            self._source_cache[sid] = {}
            return {}

        stats = data.get("summary_stats") or {}
        h_index = stats.get("h_index")
        c2 = stats.get("2yr_mean_citedness")
        metrics = {
            "source_id": sid,
            "source_name": data.get("display_name") or "",
            "issn_l": data.get("issn_l") or "",
            "country_code": data.get("country_code") or "",
            "is_oa": bool(data.get("is_oa")),
            "is_in_doaj": bool(data.get("is_in_doaj")),
            "h_index": h_index,
            "mean_citedness_2yr": round(float(c2), 3) if c2 is not None else None,
            "estrato_estimado": estimate_capes_stratum_proc1(
                h_index, c2, bool(data.get("is_in_doaj"))
            ),
        }
        self._source_cache[sid] = metrics
        return metrics

    def get_source_by_issn(self, issn: str) -> dict:
        clean = re.sub(r"[^0-9Xx]", "", issn or "").upper()
        if len(clean) == 8:
            clean = f"{clean[:4]}-{clean[4:]}"
        else:
            return {}
        cache_key = f"issn:{clean}"
        if cache_key in self._source_cache:
            return self._source_cache[cache_key]

        data = self._get(
            f"sources/issn:{clean}",
            params={
                "select": "id,display_name,issn_l,country_code,is_oa,is_in_doaj,summary_stats"
            },
        )
        if not data:
            self._source_cache[cache_key] = {}
            return {}
        stats = data.get("summary_stats") or {}
        h_index = stats.get("h_index")
        c2 = stats.get("2yr_mean_citedness")
        metrics = {
            "source_id": (data.get("id") or "").replace("https://openalex.org/", ""),
            "source_name": data.get("display_name") or "",
            "issn_l": data.get("issn_l") or clean,
            "country_code": data.get("country_code") or "",
            "is_oa": bool(data.get("is_oa")),
            "is_in_doaj": bool(data.get("is_in_doaj")),
            "h_index": h_index,
            "mean_citedness_2yr": round(float(c2), 3) if c2 is not None else None,
            "estrato_estimado": estimate_capes_stratum_proc1(
                h_index, c2, bool(data.get("is_in_doaj"))
            ),
        }
        self._source_cache[cache_key] = metrics
        return metrics

    def fetch_author_works(
        self,
        openalex_author_id: str,
        years: Tuple[int, int] = (2025, 2026),
        per_page: int = 100,
    ) -> List[dict]:
        aid = openalex_author_id.replace("https://openalex.org/", "")
        yr_filter = f"{years[0]}-{years[1]}"
        res = self._get(
            "works",
            params={
                "filter": f"author.id:{aid},publication_year:{yr_filter}",
                "per_page": per_page,
                "sort": "publication_date:desc",
                "select": (
                    "id,doi,title,publication_year,publication_date,type,language,"
                    "cited_by_count,fwci,open_access,primary_location,authorships,topics"
                ),
            },
        )
        if not res:
            return []
        return res.get("results", [])
