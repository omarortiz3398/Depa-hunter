"""
scrapers/homie.py
Scraper para homie.mx — Playwright (JS rendering).

Flujo:
  1. Por cada zona: construye URL correcta (alcaldía vs colonia).
  2. Pagina el listado y extrae datos básicos de cada tarjeta.
  3. Filtra por precio y recámaras directo del listado.
  4. Visita solo el detalle de los depas que pasan el filtro → fotos.

URL pattern:
  Alcaldía : homie.mx/inmuebles-en-renta-en-{slug}-cdmx
  Colonia  : homie.mx/inmuebles-en-renta-en-{slug}-ciudad-de-mexico-cdmx
  Filtros  : ?TOTAL_AMOUNT=BT_{min}_{max}&sorting=WEIGHT_DESC_AND_TOTAL_AMOUNT_ASC&page={n}
"""
import re
import json
import logging
import unicodedata
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

logger = logging.getLogger(__name__)

BASE_URL = "https://homie.mx"

# Las 16 alcaldías de CDMX (slugs normalizados)
ALCALDIAS = {
    "alvaro-obregon", "azcapotzalco", "benito-juarez", "coyoacan",
    "cuajimalpa-de-morelos", "cuauhtemoc", "gustavo-a-madero",
    "iztacalco", "iztapalapa", "la-magdalena-contreras",
    "miguel-hidalgo", "milpa-alta", "tlahuac", "tlalpan",
    "venustiano-carranza", "xochimilco",
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _normalizar_slug(texto: str) -> str:
    """Convierte nombre a slug: minúsculas, sin acentos, espacios→guiones."""
    nfkd = unicodedata.normalize("NFKD", texto.lower().strip())
    sin_acentos = "".join(c for c in nfkd if not unicodedata.combining(c))
    # Reemplazar caracteres especiales
    sin_acentos = sin_acentos.replace("ñ", "n").replace(".", "")
    return re.sub(r"\s+", "-", sin_acentos).strip("-")


def _zona_a_url(zona: str, precio_min: int, precio_max: int, pagina: int = 1) -> str:
    """Construye la URL de búsqueda de Homie para una zona."""
    slug = _normalizar_slug(zona)
    sufijo = "-cdmx" if slug in ALCALDIAS else "-ciudad-de-mexico-cdmx"
    path = f"/inmuebles-en-renta-en-{slug}{sufijo}"
    params = (
        f"?TOTAL_AMOUNT=BT_{precio_min}_{precio_max}"
        f"&sorting=WEIGHT_DESC_AND_TOTAL_AMOUNT_ASC"
        f"&page={pagina}"
    )
    return BASE_URL + path + params


def _parse_precio(texto: str) -> int | None:
    m = re.search(r'\$\s*([\d,]+)', texto)
    return int(m.group(1).replace(",", "")) if m else None


def _parse_int(texto: str) -> int | None:
    m = re.search(r"\d+", str(texto))
    return int(m.group()) if m else None


def _parse_float(texto: str) -> float | None:
    m = re.search(r"[\d.]+", str(texto))
    return float(m.group()) if m else None


# ── Scraper principal ─────────────────────────────────────────────────────────

def scrapear(precio_min: int = 0, precio_max: int = 16000,
             recamaras_min: int = 1, zonas: list = None) -> list[dict]:

    if not zonas:
        logger.warning("[homie] No hay zonas configuradas.")
        return []

    todos = []
    urls_vistas = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        for zona in zonas:
            logger.info(f"[homie] Zona: '{zona}'")
            depas_zona = _scrapear_zona(
                browser, zona, precio_min, precio_max, recamaras_min, urls_vistas
            )
            todos.extend(depas_zona)
            logger.info(f"[homie] '{zona}' → {len(depas_zona)} depas")

        browser.close()

    logger.info(f"[homie] Total: {len(todos)} depas encontrados")
    return todos


def _scrapear_zona(browser, zona: str, precio_min: int, precio_max: int,
                   recamaras_min: int, urls_vistas: set) -> list[dict]:
    depas = []
    pagina = 1

    while True:
        url = _zona_a_url(zona, precio_min, precio_max, pagina)
        logger.info(f"[homie] Página {pagina}: {url}")

        page = browser.new_page()
        try:
            page.goto(url, timeout=30_000)
            page.wait_for_load_state("networkidle", timeout=20_000)

            # Scroll para lazy-load
            for _ in range(3):
                page.keyboard.press("End")
                page.wait_for_timeout(800)

            # Extraer listings de la página
            listings = _extraer_listings_pagina(page, urls_vistas)

            if not listings:
                page.close()
                break

            # Filtrar por precio (safety net: la URL ya filtra pero el carrusel lo ignora)
            listings = [
                l for l in listings
                if l.get("precio") is None or (precio_min <= l["precio"] <= precio_max)
            ]

            # Filtrar por recámaras
            listings = [
                l for l in listings
                if l.get("recamaras") is None or l["recamaras"] >= recamaras_min
            ]

            logger.info(f"[homie] Página {pagina}: {len(listings)} depas tras filtros")

            # Ver si hay página siguiente
            texto = page.inner_text("body")
            total_match = re.search(r'(\d+)\s*(?:inmuebles|departamentos|resultados)', texto)
            total = int(total_match.group(1)) if total_match else 0
            hay_siguiente = (pagina * 10) < total

        except PWTimeout:
            logger.error(f"[homie] Timeout página {pagina} zona '{zona}'")
            page.close()
            break
        except Exception as e:
            logger.error(f"[homie] Error página {pagina} zona '{zona}': {e}")
            page.close()
            break
        finally:
            try:
                page.close()
            except Exception:
                pass

        # Visitar detalle solo para obtener fotos
        for listing in listings:
            try:
                fotos = _obtener_fotos(browser, listing["url"])
                listing["fotos"] = fotos
            except Exception as e:
                logger.warning(f"[homie] Error fotos {listing['url']}: {e}")
                listing["fotos"] = []
            depas.append(listing)

        if not hay_siguiente:
            break
        pagina += 1

    return depas


def _extraer_listings_pagina(page, urls_vistas: set) -> list[dict]:
    """Extrae datos básicos de cada tarjeta en la página de listado."""
    listings = []

    # Obtener todos los links de detalle en orden
    links = page.query_selector_all("a[href*='/detalle/']")

    for link in links:
        href = link.get_attribute("href") or ""
        if not href:
            continue
        if not href.startswith("http"):
            href = BASE_URL + href
        if href in urls_vistas:
            continue
        urls_vistas.add(href)

        # Intentar leer texto de la tarjeta desde el link y su contenedor
        try:
            texto_card = link.inner_text() or ""
        except Exception:
            texto_card = ""

        # Parsear datos del texto de la tarjeta
        precio    = _parse_precio(texto_card)
        recamaras = _parse_int(re.search(r'(\d+)\s*rec[aá]mara', texto_card.lower()).group(1)) if re.search(r'(\d+)\s*rec[aá]mara', texto_card.lower()) else None
        banos     = _parse_float(re.search(r'(\d+)\s*ba[ñn]o', texto_card.lower()).group(1)) if re.search(r'(\d+)\s*ba[ñn]o', texto_card.lower()) else None
        metros    = _parse_float(re.search(r'(\d+)\s*mt2', texto_card.lower()).group(1)) if re.search(r'(\d+)\s*mt2', texto_card.lower()) else None

        # Título y dirección: primeras líneas no vacías
        lineas = [l.strip() for l in texto_card.split("\n") if l.strip() and not l.strip().startswith("$")]
        titulo    = lineas[0] if lineas else ""
        direccion = lineas[1] if len(lineas) > 1 else ""

        listings.append({
            "url":          href,
            "portal":       "homie",
            "titulo":       titulo,
            "precio":       precio,
            "recamaras":    recamaras,
            "banos":        banos,
            "metros":       metros,
            "direccion":    direccion,
            "lat":          None,
            "lng":          None,
            "fotos":        [],
            "distancia_km": None,
            "zona_match":   None,
        })

    return listings


def _obtener_fotos(browser, url: str) -> list[str]:
    """Visita la página de detalle y extrae las fotos del anuncio."""
    page = browser.new_page()
    try:
        page.goto(url, timeout=20_000)
        page.wait_for_load_state("domcontentloaded", timeout=15_000)

        fotos = []
        for img in page.query_selector_all("img[src*='publications-media'], img[src*='homierent']"):
            src = img.get_attribute("src") or ""
            if src and src not in fotos and "Logo" not in src and ".svg" not in src:
                fotos.append(src)
        return fotos[:5]
    except Exception as e:
        logger.warning(f"[homie] Error fotos detalle: {e}")
        return []
    finally:
        page.close()
