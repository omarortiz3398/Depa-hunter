"""
core/deduplicator.py
Filtra depas ya vistos usando la base de datos.
"""
from core.database import ya_visto, guardar_depa


def filtrar_nuevos(depas: list[dict], db_path: str) -> list[dict]:
    """
    Recibe lista de depas scrapeados.
    Guarda los nuevos en DB y retorna solo los que no habían sido vistos.
    """
    nuevos = []
    for depa in depas:
        url = depa.get("url", "")
        if not url:
            continue
        es_nuevo = guardar_depa(depa, db_path)
        if es_nuevo:
            nuevos.append(depa)
    return nuevos
