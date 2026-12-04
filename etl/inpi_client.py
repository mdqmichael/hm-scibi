"""
Conector para XML da Revista da Propriedade Industrial (RPI / INPI) —
Secao VII (Programas de Computador / Softwares) e Patentes.

Permite cruzar registros de software e depositos de patentes de 2025-2026
publicados semanalmente em formato XML aberto pelo INPI filtrando pelo
titular (ex: Universidade Federal do Tocantins / UFT) ou pelos criadores (docentes).
"""

from __future__ import annotations

import glob
import os
import xml.etree.ElementTree as ET
from typing import Dict, List, Set

from etl.openalex_client import normalize_text


def parse_inpi_rpi_xml_folder(
    xml_dir: str,
    institution_terms: List[str],
    docente_names: Set[str],
    min_year: int = 2025,
) -> List[Dict]:
    """
    Le arquivos XML da RPI/INPI colocados em `xml_dir` (ou baixados no CI)
    e extrai registros de Programa de Computador (Softwares) e Patentes
    vinculados a instituicao ou aos docentes alvo.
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
            # Formatos comuns: dd/mm/yyyy ou yyyy-mm-dd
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
