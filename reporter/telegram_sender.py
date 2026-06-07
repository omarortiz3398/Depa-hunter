"""
reporter/telegram_sender.py
Genera el dashboard HTML y lo envía como archivo adjunto a Telegram.
Las imágenes se embeben como base64 para que funcionen en iOS/Android sin internet.
"""
import logging
import os
import base64
import requests
from datetime import datetime

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"
}


def _reducir_url_imagen(url: str) -> str:
    """Reduce la resolución de imágenes de Homie de 1920px a 480px."""
    import re
    return re.sub(r'width=\d+', 'width=480', url)


def _imagen_a_base64(url: str) -> str | None:
    """Descarga una imagen (reducida) y la convierte a data URL base64."""
    try:
        url_pequeña = _reducir_url_imagen(url)
        resp = requests.get(url_pequeña, timeout=10, headers=HEADERS)
        resp.raise_for_status()
        content_type = resp.headers.get("Content-Type", "image/jpeg").split(";")[0]
        b64 = base64.b64encode(resp.content).decode("utf-8")
        return f"data:{content_type};base64,{b64}"
    except Exception as e:
        logger.warning(f"[reporter] No se pudo descargar imagen {url}: {e}")
        return None


def _embeber_fotos(fotos: list) -> list[str]:
    """Convierte lista de URLs de fotos a base64. Máximo 2 fotos para reducir peso."""
    resultado = []
    for url in (fotos or [])[:2]:
        b64 = _imagen_a_base64(url)
        if b64:
            resultado.append(b64)
    return resultado

TEMPLATE_PATH = os.path.join(os.path.dirname(__file__), "template.html")


def _formatear_precio(precio):
    if precio is None:
        return "N/D"
    return f"${precio:,}"


def _generar_chip(emoji, valor, unidad=""):
    if valor is None:
        return ""
    return f'<div class="chip">{emoji} {valor}{unidad}</div>'


def _generar_depa_html(depa, rank):
    fotos_html = ""
    fotos_b64 = _embeber_fotos(depa.get("fotos") or [])
    for foto in fotos_b64:
        fotos_html += f'<img src="{foto}" alt="foto" />'

    chips = "".join(filter(None, [
        _generar_chip("🛏", depa.get("recamaras"), " rec"),
        _generar_chip("🚿", depa.get("banos"), " baños"),
        _generar_chip("📐", depa.get("metros"), " m²"),
        _generar_chip("📍", f"{depa['distancia_km']} km" if depa.get("distancia_km") else None),
    ]))

    zona_html = ""
    if depa.get("resumen_zona"):
        zona_html = f'<div class="depa-zona">🗺 {depa["resumen_zona"]}</div>'

    score = depa.get("score_ia", "—")
    score_html = f'<div class="depa-score">⭐ {score}/10</div>' if score else ""

    return f"""
    <div class="depa">
      <div class="depa-header">
        <div class="depa-rank">{rank}</div>
        <div style="flex:1">
          <div style="font-size:13px;font-weight:600">{str(depa.get("titulo","Sin título"))[:60]}</div>
        </div>
        <div class="depa-portal">{depa.get("portal","")}</div>
        {score_html}
      </div>
      {"<div class='depa-fotos'>" + fotos_html + "</div>" if fotos_html else ""}
      <div class="depa-body">
        <div class="depa-precio">{_formatear_precio(depa.get("precio"))} <span>MXN/mes</span></div>
        <div class="depa-chips">{chips}</div>
        {zona_html}
        <a class="depa-cta" href="{depa.get('url','#')}">Ver anuncio →</a>
      </div>
    </div>
    """


def generar_html(depas_top: list, todos_nuevos: list,
                 zonas: list = None, precio_max: int = None) -> str:
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        template = f.read()

    fecha = datetime.now().strftime("%d/%m/%Y %H:%M")
    precios = [d["precio"] for d in todos_nuevos if d.get("precio")]
    precio_promedio = _formatear_precio(int(sum(precios) / len(precios))) if precios else "N/D"
    precio_min_val  = _formatear_precio(min(precios)) if precios else "N/D"
    precio_max_val  = _formatear_precio(max(precios)) if precios else "N/D"
    precio_max_fmt  = _formatear_precio(precio_max) if precio_max else "N/D"
    zonas_txt = ", ".join(zonas) if zonas else "CDMX"

    depas_html = "".join(_generar_depa_html(d, i + 1) for i, d in enumerate(depas_top))

    return (
        template
        .replace("{{fecha}}", fecha)
        .replace("{{total_nuevos}}", str(len(todos_nuevos)))
        .replace("{{precio_promedio}}", precio_promedio)
        .replace("{{precio_min}}", precio_min_val)
        .replace("{{precio_max}}", precio_max_val)
        .replace("{{precio_max_fmt}}", precio_max_fmt)
        .replace("{{zonas}}", zonas_txt)
        .replace("{{top_n}}", str(len(depas_top)))
        .replace("{{depas_html}}", depas_html)
    )

TELEGRAM_API = "https://api.telegram.org/bot{token}/sendDocument"


def enviar_reporte(html: str, cfg: dict):
    """
    Guarda el HTML como archivo temporal y lo manda al chat de Telegram.
    cfg debe tener: token, chat_id
    """
    token = cfg["token"]
    chat_id = cfg["chat_id"]

    fecha = datetime.now().strftime("%Y-%m-%d_%H-%M")
    nombre_archivo = f"depa-hunter_{fecha}.html"

    url = TELEGRAM_API.format(token=token)

    try:
        response = requests.post(
            url,
            data={
                "chat_id": chat_id,
                "caption": f"🏠 depa-hunter · {fecha}\nAbre el archivo en tu navegador para ver el dashboard.",
            },
            files={
                "document": (nombre_archivo, html.encode("utf-8"), "text/html"),
            },
            timeout=120,
        )
        response.raise_for_status()
        logger.info(f"[telegram] Reporte enviado: {nombre_archivo}")
    except Exception as e:
        logger.error(f"[telegram] Error enviando reporte: {e}")
        raise
