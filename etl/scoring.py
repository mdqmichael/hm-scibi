"""
Motor de pontuacao e indicadores CAPES configuravel.

Combina:
- Pesos por estrato (escala A1-A8 do Procedimento 1 / Qualis 2025-2028)
- Pesos por Producao Tecnica e Tecnologica (Software registrado INPI vs sem registro, Patente, Produto, Processo)
- Pesos por Livros, Capitulos e Anais
- Bonus opcional para coautoria com discente/egresso do PPG (indicador-chave da ficha CAPES)
"""

from __future__ import annotations

from typing import Dict, Optional

DEFAULT_WEIGHTS: Dict[str, float] = {
    "A1": 100.0,
    "A2": 85.0,
    "A3": 70.0,
    "A4": 55.0,
    "A5": 40.0,
    "A6": 30.0,
    "A7": 20.0,
    "A8": 10.0,
    "ARTIGO_SEM_ESTRATO": 15.0,
    "SOFTWARE_REGISTRADO": 70.0,
    "SOFTWARE_SEM_REGISTRO": 35.0,
    "PATENTE": 90.0,
    "LIVRO": 60.0,
    "ANAIS": 15.0,
    "TECNICA_OUTRA": 25.0,
    "ARTISTICA": 20.0,
    "BONUS_COAUTORIA_DISCENTE": 10.0,
}


def compute_capes_score(record: dict, weights: Optional[Dict[str, float]] = None) -> float:
    w = weights or DEFAULT_WEIGHTS
    subtipo = (record.get("subtipo") or "").upper()
    tipo = (record.get("tipo") or "").upper()
    estrato = (record.get("estrato") or "").upper()

    base = 0.0
    if "ARTIGO" in subtipo:
        if estrato in w:
            base = float(w[estrato])
        else:
            base = float(w.get("ARTIGO_SEM_ESTRATO", 15.0))
    elif "APLICATIVO" in subtipo or "SOFTWARE" in subtipo:
        has_reg = bool(record.get("registro_software") or record.get("codigo_registro"))
        base = float(
            w.get("SOFTWARE_REGISTRADO", 70.0)
            if has_reg
            else w.get("SOFTWARE_SEM_REGISTRO", 35.0)
        )
    elif "PATENTE" in subtipo:
        base = float(w.get("PATENTE", 90.0))
    elif "LIVRO" in subtipo:
        base = float(w.get("LIVRO", 60.0))
    elif "ANAIS" in subtipo:
        base = float(w.get("ANAIS", 15.0))
    elif "TÉCNICA" in tipo or "TECNICA" in tipo:
        base = float(w.get("TECNICA_OUTRA", 25.0))
    else:
        base = float(w.get("ARTISTICA", 20.0))

    if record.get("tem_discente_ou_egresso"):
        base += float(w.get("BONUS_COAUTORIA_DISCENTE", 10.0))

    if record.get("glosa"):
        return 0.0

    return round(base, 2)
