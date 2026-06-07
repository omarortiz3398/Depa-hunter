"""
ai/analyzer.py
Usa Google Gemini Flash para rankear departamentos y generar resúmenes de zona.

Tier gratuito de Google AI Studio: 1,000,000 tokens/día sin costo.
Para este proyecto (~9,000 tokens/ejecución) es prácticamente ilimitado.

Precios si se excede el tier gratuito (referencia):
  - gemini-2.5-flash: $0.15/M tokens entrada, $0.60/M tokens salida
  - Costo estimado por ejecución: ~$0.0009 USD
"""
import logging
import json
import sqlite3
import os
from datetime import datetime, date

import google.generativeai as genai

logger = logging.getLogger(__name__)

# ── Precios de referencia para tracking de costo (USD por token) ─────────────
PRECIO_INPUT_POR_TOKEN  = 0.10  / 1_000_000   # $0.10 por millón
PRECIO_OUTPUT_POR_TOKEN = 0.40  / 1_000_000   # $0.40 por millón

SYSTEM_PROMPT = """Eres un experto en bienes raíces en la Ciudad de México.
Evalúa departamentos en renta y asigna un puntaje del 1 al 10.
Considera: precio-valor, ubicación, características del inmueble y zona.
Responde SIEMPRE con JSON válido, sin texto adicional ni bloques de código."""

RANKING_PROMPT = """Evalúa estos departamentos en renta en CDMX y responde con este JSON exacto:

{{
  "rankings": [
    {{
      "url": "<url>",
      "score": <1-10>,
      "resumen_zona": "<2-3 oraciones: tipo de colonia, seguridad, servicios, ambiente>"
    }}
  ]
}}

Criterios:
- Precio máximo de referencia: {precio_max} MXN/mes
- Zona objetivo: Polanco / Azcapotzalco y alrededores CDMX
- Valora positivamente: precio bajo, buena zona, más m², cercanía al punto de referencia
- Valora negativamente: zona conflictiva, precio alto, info incompleta

Departamentos:
{depas_json}"""


# ── Cost tracker en SQLite ────────────────────────────────────────────────────

def _get_costo_acumulado(db_path: str) -> float:
    """Retorna el costo total acumulado en USD desde el inicio."""
    try:
        conn = sqlite3.connect(db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS costos_ia (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha   TEXT,
                tokens_input  INTEGER,
                tokens_output INTEGER,
                costo_usd     REAL
            )
        """)
        conn.commit()
        row = conn.execute("SELECT SUM(costo_usd) FROM costos_ia").fetchone()
        conn.close()
        return row[0] or 0.0
    except Exception:
        return 0.0


def _registrar_costo(db_path: str, tokens_input: int, tokens_output: int):
    costo = (tokens_input * PRECIO_INPUT_POR_TOKEN) + (tokens_output * PRECIO_OUTPUT_POR_TOKEN)
    try:
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO costos_ia (fecha, tokens_input, tokens_output, costo_usd) VALUES (?,?,?,?)",
            (date.today().isoformat(), tokens_input, tokens_output, costo),
        )
        conn.commit()
        conn.close()
        logger.info(f"[ai] Tokens usados — input: {tokens_input}, output: {tokens_output} | Costo sesión: ${costo:.5f} USD")
    except Exception as e:
        logger.warning(f"[ai] No se pudo registrar costo: {e}")
    return costo


# ── Función principal ─────────────────────────────────────────────────────────

def rankear_depas(
    depas: list[dict],
    precio_max: int,
    api_key: str,
    model: str,
    top_n: int = 5,
    costo_limite_usd: float = 5.0,
    db_path: str = "data/depas.db",
) -> list[dict]:
    """
    Llama a Gemini Flash para rankear y enriquecer los depas.
    Retorna la lista ordenada por score (mayor primero), limitada a top_n.
    Detiene la ejecución si el costo acumulado supera costo_limite_usd.
    """
    if not depas:
        return []

    # ── Verificar límite de costo ─────────────────────────────────────────────
    costo_total = _get_costo_acumulado(db_path)
    if costo_total >= costo_limite_usd:
        logger.error(
            f"[ai] ⛔ Límite de ${costo_limite_usd} USD alcanzado "
            f"(acumulado: ${costo_total:.4f}). Abortando llamada a IA."
        )
        # Fallback: ordenar por precio sin IA
        return sorted(
            [d for d in depas if d.get("precio")],
            key=lambda x: x["precio"]
        )[:top_n]

    logger.info(f"[ai] Costo acumulado hasta ahora: ${costo_total:.4f} USD (límite: ${costo_limite_usd})")

    # ── Configurar Gemini ─────────────────────────────────────────────────────
    genai.configure(api_key=api_key)
    gemini = genai.GenerativeModel(
        model_name=model,
        system_instruction=SYSTEM_PROMPT,
        generation_config=genai.GenerationConfig(
            response_mime_type="application/json",
            temperature=0.2,
        ),
    )

    # Datos resumidos para no gastar tokens con fotos
    depas_resumidos = [
        {
            "url":          d.get("url"),
            "portal":       d.get("portal"),
            "titulo":       d.get("titulo"),
            "precio":       d.get("precio"),
            "recamaras":    d.get("recamaras"),
            "banos":        d.get("banos"),
            "metros":       d.get("metros"),
            "direccion":    d.get("direccion"),
            "distancia_km": d.get("distancia_km"),
        }
        for d in depas
    ]

    prompt = RANKING_PROMPT.format(
        depas_json=json.dumps(depas_resumidos, ensure_ascii=False, indent=2),
        precio_max=precio_max,
    )

    try:
        respuesta = gemini.generate_content(prompt)

        # Registrar costo
        usage = respuesta.usage_metadata
        _registrar_costo(
            db_path,
            tokens_input=getattr(usage, "prompt_token_count", 0),
            tokens_output=getattr(usage, "candidates_token_count", 0),
        )

        data = json.loads(respuesta.text)
        rankings = {r["url"]: r for r in data.get("rankings", [])}

    except Exception as e:
        logger.error(f"[ai] Error llamando Gemini: {e}")
        # Fallback: orden por precio
        return sorted(
            [d for d in depas if d.get("precio")],
            key=lambda x: x["precio"]
        )[:top_n]

    # Combinar scores con datos completos
    depas_enriquecidos = []
    for depa in depas:
        url = depa.get("url")
        if url in rankings:
            depa["score_ia"]     = rankings[url].get("score", 5)
            depa["resumen_zona"] = rankings[url].get("resumen_zona", "")
        else:
            depa["score_ia"]     = 5
            depa["resumen_zona"] = ""
        depas_enriquecidos.append(depa)

    return sorted(depas_enriquecidos, key=lambda x: x.get("score_ia", 0), reverse=True)[:top_n]
