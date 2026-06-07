"""
scrapers/inmuebles24.py
Scraper para inmuebles24.com — usa requests + BeautifulSoup.
El sitio renderiza el listado en HTML estático con datos JSON incrustados.

Estructura normalizada de salida: igual que homie.py
"""
import re
import json
import logging
import time
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

BASE_URL = "https://www.inmuebles24.com"
SEARCH_URL = (
    "https://www.inmuebles24.com/departamentos-en-renta-en-zona-metropolitana-del-valle-de-mexico.html"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-MX,es;q=0.9",
}


def _parse_precio(texto: str) -> int | None:
    numeros = re.sub(r"[^\d]", "", texto)
    return int(numeros) if numeros else None


def _parse_int(texto: str) -> int | None:
    m = re.search(r"\d+", str(texto))
    return int(m.group()) if m else None


def _parse_float(texto: str) -> float | None:
    m = re.search(r"[\d.]+", str(texto))
    return float(m.group()) if m else None


def scrapear(precio_max: int = 15000, recamaras_min: int = 1, paginas: int = 3) -> list[dict]:
    depas = []
    session = requests.Session()
    session.headers.update(HEADERS)

    for pagina in range(1, paginas + 1):
        params = {
            "precio-maximo": precio_max,
            "dormitorios": recamaras_min,
            "pagina": pagina,
        }
        try:
            logger.info(f"[inmuebles24] Página {pagina}...")
            resp = session.get(SEARCH_URL, params=params, timeout=20)
            resp.raise_for_status()
            nuevos = _parsear_listado(resp.text)
            depas.extend(nuevos)
            logger.info(f"[inmuebles24] +{len(nuevos)} depas en página {pagina}")
            time.sleep(1.5)  # pausa cortés
        except Exception as e:
            logger.error(f"[inmuebles24] Error en página {pagina}: {e}")
            break

    logger.info(f"[inmuebles24] Total: {len(depas)} depas")
    return depas


def _parsear_listado(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    depas = []

    # Inmuebles24 incrusta los listings en un JSON dentro de un <script>
    script_data = _extraer_json_listings(soup)
    if script_data:
        for item in script_data:
            depa = _normalizar_item(item)
            if depa:
                depas.append(depa)
        return depas

    # Fallback: parsear HTML directamente
    for tarjeta in soup.select("div[data-posting-type]"):
        depa = _parsear_tarjeta_html(tarjeta)
        if depa:
            depas.append(depa)

    return depas


def _extraer_json_listings(soup: BeautifulSoup) -> list | None:
    """Busca el JSON de listings incrustado en <script> tags."""
    for script in soup.find_all("script"):
        txt = script.string or ""
        # Patrón común en portales de Navent (dueño de Inmuebles24)
        if "window.__PRELOADED_STATE__" in txt or "initialState" in txt or "postings" in txt:
            try:
                # Extraer el objeto JSON
                m = re.search(r"window\.__PRELOADED_STATE__\s*=\s*(\{.+?\});?\s*$", txt, re.DOTALL)
                if not m:
                    m = re.search(r'"postings"\s*:\s*(\[.+?\])', txt, re.DOTALL)
                if m:
                    data = json.loads(m.group(1))
                    # Navegar hasta los listings
                    postings = (
                        data.get("listStore", {})
                        .get("results", {})
                        .get("postings", [])
                    ) or (data if isinstance(data, list) else [])
                    if postings:
                        return postings
            except (json.JSONDecodeError, AttributeError):
                pass
    return None


def _normalizar_item(item: dict) -> dict | None:
    """Convierte un item del JSON de Navent a formato normalizado."""
    try:
        url_rel = item.get("url", "") or item.get("permalink", "")
        url = url_rel if url_rel.startswith("http") else BASE_URL + url_rel
        if not url_rel:
            return None

        precio_data = item.get("priceOperationTypes", [{}])[0] if item.get("priceOperationTypes") else {}
        precio_txt = str(precio_data.get("prices", [{}])[0].get("amount", "") if precio_data.get("prices") else "")
        precio = _parse_precio(precio_txt)

        attrs = {a.get("id", ""): a.get("value") for a in item.get("mainFeatures", [])}

        # coordenadas
        geo = item.get("postingLocation", {}).get("postingGeolocation", {}).get("geolocation", {})
        lat = geo.get("latitude")
        lng = geo.get("longitude")

        # fotos
        fotos = [
            ph.get("url", "") for ph in (item.get("photos") or [])[:6]
            if ph.get("url")
        ]

        return {
            "url": url,
            "portal": "inmuebles24",
            "titulo": item.get("title", ""),
            "precio": precio,
            "recamaras": _parse_int(attrs.get("CFT100", "") or attrs.get("rooms", "")),
            "banos": _parse_float(attrs.get("CFT101", "") or attrs.get("bathrooms", "")),
            "metros": _parse_float(attrs.get("CFT109", "") or attrs.get("surface", "")),
            "direccion": item.get("address", ""),
            "lat": float(lat) if lat else None,
            "lng": float(lng) if lng else None,
            "fotos": fotos,
            "distancia_km": None,
        }
    except Exception as e:
        logger.warning(f"[inmuebles24] Error normalizando item: {e}")
        return None


def _parsear_tarjeta_html(tarjeta) -> dict | None:
    """Fallback: parsea una tarjeta HTML si no hay JSON disponible."""
    try:
        enlace = tarjeta.select_one("a[href]")
        if not enlace:
            return None
        href = enlace["href"]
        url = href if href.startswith("http") else BASE_URL + href

        precio_el = tarjeta.select_one("[class*='price'], [class*='Price']")
        precio = _parse_precio(precio_el.get_text()) if precio_el else None

        titulo_el = tarjeta.select_one("h2, h3, [class*='title']")
        titulo = titulo_el.get_text(strip=True) if titulo_el else ""

        recamaras = None
        banos = None
        metros = None
        for feature in tarjeta.select("[class*='feature'], [class*='Feature']"):
            txt = feature.get_text(strip=True).lower()
            if "rec" in txt or "hab" in txt:
                recamaras = _parse_int(txt)
            elif "baño" in txt or "bano" in txt:
                banos = _parse_float(txt)
            elif "m²" in txt or "m2" in txt:
                metros = _parse_float(txt)

        fotos = [img["src"] for img in tarjeta.select("img[src]") if img.get("src")][:6]

        return {
            "url": url,
            "portal": "inmuebles24",
            "titulo": titulo,
            "precio": precio,
            "recamaras": recamaras,
            "banos": banos,
            "metros": metros,
            "direccion": titulo,
            "lat": None,
            "lng": None,
            "fotos": fotos,
            "distancia_km": None,
        }
    except Exception as e:
        logger.warning(f"[inmuebles24] Error en tarjeta HTML: {e}")
        return None
