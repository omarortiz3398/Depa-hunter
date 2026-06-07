"""
core/geo_filter.py
Filtra departamentos por zona (colonia/alcaldía) en lugar de radio geográfico.
Busca coincidencias de texto en dirección, título y URL del anuncio.
"""
import re
import unicodedata


def _normalizar(texto: str) -> str:
    """Quita acentos y pone en minúsculas para comparación robusta."""
    if not texto:
        return ""
    nfkd = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _zona_a_keywords(zona: str) -> list[str]:
    """
    Convierte un slug de zona en variantes de búsqueda.
    Ej: "roma-norte" → ["roma norte", "roma-norte", "romanorte", "roma"]
    """
    normalizada = _normalizar(zona)
    sin_guion = normalizada.replace("-", " ")
    variantes = {normalizada, sin_guion, normalizada.replace("-", "")}
    # Agregar primera palabra como fallback (ej: "polanco" de "polanco-chapultepec")
    primera = sin_guion.split()[0]
    if len(primera) > 4:
        variantes.add(primera)
    return list(variantes)


def filtrar_por_zonas(depas: list[dict], zonas: list[str]) -> list[dict]:
    """
    Filtra depas cuya dirección, título o URL mencione alguna de las zonas.
    Los depas sin dirección se incluyen con zona_match=None para no perderlos.
    """
    if not zonas:
        return depas

    # Construir mapa de keywords por zona
    keywords_por_zona = {zona: _zona_a_keywords(zona) for zona in zonas}

    resultado = []
    for depa in depas:
        # Texto a buscar: dirección + título + URL
        textos = [
            depa.get("direccion") or "",
            depa.get("titulo") or "",
            depa.get("url") or "",
        ]
        texto_busqueda = _normalizar(" ".join(textos))

        zona_encontrada = None
        for zona, keywords in keywords_por_zona.items():
            if any(kw in texto_busqueda for kw in keywords):
                zona_encontrada = zona
                break

        if zona_encontrada:
            depa["zona_match"] = zona_encontrada
            resultado.append(depa)
        elif not any([textos[0].strip(), textos[1].strip()]):
            # Sin dirección ni título: incluir de todas formas
            depa["zona_match"] = None
            resultado.append(depa)

    return resultado
