"""
core/database.py
Maneja la base de datos SQLite para historial y deduplicación de depas.
"""
import sqlite3
import os
from datetime import datetime


def get_connection(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str):
    """Crea las tablas si no existen."""
    conn = get_connection(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS depas (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            url         TEXT UNIQUE NOT NULL,
            portal      TEXT,
            titulo      TEXT,
            precio      INTEGER,
            recamaras   INTEGER,
            banos       REAL,
            metros      REAL,
            direccion   TEXT,
            lat         REAL,
            lng         REAL,
            distancia_km REAL,
            fotos       TEXT,       -- JSON array de URLs
            resumen_ia  TEXT,
            score_ia    INTEGER,
            primera_vez TEXT,       -- fecha ISO
            ultima_vez  TEXT
        )
    """)
    conn.commit()
    conn.close()


def ya_visto(url: str, db_path: str) -> bool:
    conn = get_connection(db_path)
    row = conn.execute("SELECT id FROM depas WHERE url = ?", (url,)).fetchone()
    conn.close()
    return row is not None


def guardar_depa(depa: dict, db_path: str):
    """Inserta o actualiza un depa. Retorna True si es nuevo."""
    conn = get_connection(db_path)
    hoy = datetime.now().isoformat()
    import json

    existing = conn.execute("SELECT id FROM depas WHERE url = ?", (depa["url"],)).fetchone()
    if existing:
        conn.execute(
            "UPDATE depas SET ultima_vez = ?, precio = ?, fotos = ? WHERE url = ?",
            (hoy, depa.get("precio"), json.dumps(depa.get("fotos", [])), depa["url"]),
        )
        conn.commit()
        conn.close()
        return False  # no es nuevo
    else:
        conn.execute(
            """INSERT INTO depas
               (url, portal, titulo, precio, recamaras, banos, metros,
                direccion, lat, lng, distancia_km, fotos, primera_vez, ultima_vez)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                depa.get("url"),
                depa.get("portal"),
                depa.get("titulo"),
                depa.get("precio"),
                depa.get("recamaras"),
                depa.get("banos"),
                depa.get("metros"),
                depa.get("direccion"),
                depa.get("lat"),
                depa.get("lng"),
                depa.get("distancia_km"),
                json.dumps(depa.get("fotos", [])),
                hoy,
                hoy,
            ),
        )
        conn.commit()
        conn.close()
        return True  # es nuevo


def guardar_score(url: str, score: int, resumen: str, db_path: str):
    conn = get_connection(db_path)
    conn.execute(
        "UPDATE depas SET score_ia = ?, resumen_ia = ? WHERE url = ?",
        (score, resumen, url),
    )
    conn.commit()
    conn.close()
