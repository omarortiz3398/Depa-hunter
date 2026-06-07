"""
main.py — depa-hunter
Orquestador principal.
Uso: python3.12 main.py
"""
import re
import logging
import sys
import yaml

from core.database import init_db
from core.deduplicator import filtrar_nuevos
from ai.analyzer import rankear_depas
from reporter.telegram_sender import generar_html, enviar_reporte

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)
CONFIG_PATH = "config.yaml"


def cargar_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _guardar_zonas(zonas: list):
    """Actualiza solo las líneas de zonas en config.yaml sin tocar otros campos."""
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        contenido = f.read()
    zonas_yaml = "\n".join(f"    - {z}" for z in zonas)
    nueva = f"  zonas:\n{zonas_yaml}"
    # Solo reemplaza el bloque zonas: + sus líneas de lista (  - item)
    contenido_nuevo = re.sub(
        r"  zonas:\n(?:    - [^\n]+\n?)*",
        nueva + "\n",
        contenido,
    )
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        f.write(contenido_nuevo)


def pedir_zonas(cfg: dict) -> list[str]:
    """Pregunta al usuario las zonas. Guarda en config si cambian."""
    zonas_guardadas = cfg["location"].get("zonas") or []

    print("\n" + "─" * 50)
    print("🏠  depa-hunter · ¿Dónde buscamos hoy?")
    print("─" * 50)
    if zonas_guardadas:
        print(f"Zonas guardadas : {', '.join(zonas_guardadas)}")
    print("Ejemplos        : Azcapotzalco, Miguel Hidalgo, San Pedro de los Pinos")
    entrada = input(
        "Escribe zonas separadas por coma (Enter = usar guardadas): "
    ).strip()

    if entrada:
        zonas = [z.strip() for z in entrada.split(",") if z.strip()]
        _guardar_zonas(zonas)
        print(f"✅ Guardado.\n")
    else:
        zonas = zonas_guardadas

    if not zonas:
        print("⚠️  No hay zonas. Escribe al menos una.")
        sys.exit(1)

    print(f"Buscando en: {', '.join(zonas)}\n")
    return zonas


def correr_scraper(nombre: str, cfg: dict, zonas: list) -> list[dict]:
    loc = cfg["location"]
    if nombre == "homie":
        from scrapers.homie import scrapear
        return scrapear(
            precio_min=loc.get("precio_min", 0),
            precio_max=loc.get("precio_max", 16000),
            recamaras_min=loc.get("recamaras_min", 1),
            zonas=zonas,
        )
    elif nombre == "inmuebles24":
        from scrapers.inmuebles24 import scrapear
        return scrapear(
            precio_max=loc.get("precio_max", 16000),
            recamaras_min=loc.get("recamaras_min", 1),
        )
    else:
        logger.warning(f"Scraper desconocido: {nombre}")
        return []


def main():
    logger.info("═══════════════════════════════════════")
    logger.info("  depa-hunter  🏠  iniciando...")
    logger.info("═══════════════════════════════════════")

    cfg = cargar_config()
    db_path = cfg["database"]["path"]

    # 1. Preguntar zonas
    zonas = pedir_zonas(cfg)

    # 2. Inicializar base de datos
    init_db(db_path)

    # 3. Scrapear
    todos_depas = []
    for scraper_nombre in cfg.get("scrapers", []):
        logger.info(f"── Scrapeando {scraper_nombre}...")
        try:
            depas = correr_scraper(scraper_nombre, cfg, zonas)
            todos_depas.extend(depas)
        except Exception as e:
            logger.error(f"Error en scraper {scraper_nombre}: {e}")

    logger.info(f"Total scrapeados: {len(todos_depas)}")

    if not todos_depas:
        logger.warning("Ningún depa encontrado. Revisa las zonas o el presupuesto.")
        sys.exit(0)

    # 4. Deduplicación
    # depas_nuevos = filtrar_nuevos(todos_depas, db_path)  # activar en producción
    depas_nuevos = todos_depas  # TESTING: mostrar todos
    logger.info(f"Depas para reporte: {len(depas_nuevos)}")

    # 5. Rankeo con IA
    ai_cfg = cfg["ai"]
    top_n = cfg.get("report", {}).get("top_n", 5)
    logger.info(f"Rankeando top {top_n} con Gemini...")
    top_depas = rankear_depas(
        depas_nuevos,
        precio_max=cfg["location"].get("precio_max", 16000),
        api_key=ai_cfg["api_key"],
        model=ai_cfg["model"],
        top_n=top_n,
        costo_limite_usd=ai_cfg.get("costo_limite_usd", 5.0),
        db_path=db_path,
    )
    logger.info(f"Top {len(top_depas)} depas seleccionados")

    # 6. Reporte → Telegram
    html = generar_html(
        top_depas, depas_nuevos,
        zonas=zonas,
        precio_max=cfg["location"].get("precio_max"),
    )
    logger.info("Enviando reporte por Telegram...")
    enviar_reporte(html, cfg["telegram"])

    logger.info("✅ Listo.")


if __name__ == "__main__":
    main()
