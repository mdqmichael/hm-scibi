"""
Conector para XML da Revista da Propriedade Industrial (RPI / INPI) —
Secao VII (Programas de Computador / Softwares) e Patentes.

Funcionalidades v1.5:
1. Crawler automatico opcional (`fetch_latest_inpi_rpi_xmls`) que consulta o portal
   oficial aberto https://revistas.inpi.gov.br/rpi/ e baixa os XMLs semanais de
   Programas de Computador de 2025-2026 para `data_inpi/` (com cache local e
   fallback seguro caso o portal do INPI esteja instavel).
2. Parser `parse_inpi_rpi_xml_folder` que cruza os registros pelo titular
   (Universidade Federal do Tocantins / UFT) ou pelos criadores (docentes).
"""

from __future__ import annotations

import glob
import io
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from typing import Dict, List, Set

import requests

from etl.openalex_client import normalize_text

INPI_RPI_URL = "https://revistas.inpi.gov.br/rpi/"


def fetch_latest_inpi_rpi_xmls(xml_dir: str, max_editions: int = 8) -> int:
    """
    Tenta baixar automaticamente os XMLs mais recentes da Secao VII (Programas de Computador)
    de https://revistas.inpi.gov.br/rpi/ caso ainda nao estejam em cache em `xml_dir`.
    Retorna a quantidade de novos arquivos XML extraidos.
    """
    os.makedirs(xml_dir, exist_ok=True)
    added = 0
    try:
        resp = requests.get(
            INPI_RPI_URL,
            timeout=15,
            headers={"User-Agent": "HM-SciBI-CAPES/1.5"},
        )
        if resp.status_code != 200:
            return 0
        # Links tipicos de Programa de Computador na RPI: .../PC28xx.zip ou .../xml/PC28xx.zip
        links = re.findall(r'href=["\']([^"\']*PC\d+[^"\']*\.(?:zip|xml))["\']', resp.text, re.I)
        seen = set()
        ordered = []
        for lnk in links:
            full = lnk if lnk.startswith("http") else f"https://revistas.inpi.gov.br/rpi/{lnk.lstrip('/')}"
            if full not in seen:
                seen.add(full)
                ordered.append(full)

        for url in ordered[:max_editions]:
            fname = url.split("/")[-1].split("?")[0]
            stem = os.path.splitext(fname)[0]
            if glob.glob(os.path.join(xml_dir, f"*{stem}*.xml")):
                continue
            try:
                r = requests.get(url, timeout=25, headers={"User-Agent": "HM-SciBI-CAPES/1.5"})
                if r.status_code != 200:
                    continue
                if fname.lower().endswith(".zip"):
                    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
                        for member in zf.namelist():
                            if member.lower().endswith(".xml"):
                                out_name = f"{stem}_{os.path.basename(member)}"
                                with open(os.path.join(xml_dir, out_name), "wb") as out_f:
                                    out_f.write(zf.read(member))
                                added += 1
                elif fname.lower().endswith(".xml"):
                    with open(os.path.join(xml_dir, fname), "wb") as out_f:
                        out_f.write(r.content)
                    added += 1
            except Exception:
                continue
    except Exception:
        return added
    return added


def parse_inpi_rpi_xml_folder(
    xml_dir: str,
    institution_terms: List[str],
    docente_names: Set[str],
    min_year: int = 2025,
) -> List[Dict]:
    """
    Le arquivos XML da RPI/INPI em `xml_dir` e extrai registros de Programa de Computador
    (Softwares) e Patentes vinculados a instituicao ou aos docentes alvo.
    """
    if not xml_dir or not os.path.isdir(xml_dir):
        return []

    inst_norm = [normalize_text(t) for t in institution_terms if t]
    doc_norm = {normalize_text(d): d for d in docente_names if d}
    records: List[Dict] = []

    for xml_path in sorted(glob.glob(os.path.join(xml_dir, "*.xml"))):
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
        except Exception:
            continue

        rpi_num = root.attrib.get("numero", "")
        rpi_data = root.attrib.get("dataPublicacao", "")
        year = 0
        if len(rpi_data) >= 4:
            parts = rpi_data.replace("-", "/").split("/")
            for p in parts:
                if len(p) == 4 and p.isdigit():
                    year = int(p)
                    break
        if year and year < min_year:
            continue

        for despacho in root.findall(".//despacho"):
            proc = despacho.find(".//processo-programa")
            subtipo = "DESENVOLVIMENTO DE APLICATIVO"
            if proc is None:
                proc = despacho.find(".//processo-patente")
                subtipo = "PATENTE"
            if proc is None:
                continue

            numero = (proc.findtext("numero") or "").strip()
            titulo = (proc.findtext("titulo") or "").strip()
            titulares = [
                (el.text or "").strip()
                for el in proc.findall(".//titular/nome-completo")
                if el.text
            ]
            criadores = [
                (el.text or "").strip()
                for el in proc.findall(".//criador/nome-completo")
                + proc.findall(".//inventor/nome-completo")
                if el.text
            ]

            tit_norm = " ".join(normalize_text(t) for t in titulares)
            matched_docs = [
                doc_norm[normalize_text(c)]
                for c in criadores
                if normalize_text(c) in doc_norm
            ]
            matched_inst = any(t in tit_norm for t in inst_norm)

            if not (matched_docs or matched_inst):
                continue

            records.append(
                {
                    "id": f"INPI-{numero or len(records)}",
                    "ano": year or min_year,
                    "titulo": titulo or f"Registro INPI {numero}",
                    "tipo": "TÉCNICA",
                    "subtipo": subtipo,
                    "fonte": "INPI_RPI",
                    "codigo_registro": numero,
                    "rpi": rpi_num,
                    "data_publicacao": rpi_data,
                    "titulares": titulares,
                    "criadores": criadores,
                    "docentes_casados": matched_docs,
                }
            )

    return records
