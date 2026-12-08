"""Punto de partida de la demostración.

El historial ficticio cubre del 01-10-2026 al 30-11-2026 y termina en un
momento concreto (lunes 16-11-2026 09:15). Con la hora real del computador
el sistema caería fuera de esos datos y todo se vería vacío, así que:

  * al generar los datos se guarda una copia intacta en datos/inicio_demo/;
  * si esa copia existe y el reloj no está fijado, el sistema arranca en el
    momento de la demo en vez de usar la hora real;
  * reiniciar() devuelve datos y reloj a esa copia, para repetir la demo
    desde el mismo estado cuantas veces se quiera.

Fuera del modo demo (sin carpeta inicio_demo) nada cambia: rige la hora real.
"""
import json
import os
import shutil

from .tiempo import leer_momento

CARPETA_INICIO = "inicio_demo"
ARCHIVO_RELOJ = "reloj.json"


def carpeta_inicio(carpeta_datos):
    return os.path.join(carpeta_datos, CARPETA_INICIO)


def _archivos(carpeta):
    """CSV y reloj de una carpeta de datos (no incluye subcarpetas)."""
    return [f for f in os.listdir(carpeta)
            if f.endswith(".csv") or f == ARCHIVO_RELOJ] if os.path.isdir(carpeta) else []


def hay_demo(carpeta_datos):
    return os.path.exists(os.path.join(carpeta_inicio(carpeta_datos), ARCHIVO_RELOJ))


def momento_inicio(carpeta_datos):
    """Momento en que empieza la demo, o None si no hay modo demo."""
    if not hay_demo(carpeta_datos):
        return None
    with open(os.path.join(carpeta_inicio(carpeta_datos), ARCHIVO_RELOJ), encoding="utf-8") as f:
        valor = json.load(f).get("simulado")
    return leer_momento(valor) if valor else None


def guardar_inicio(carpeta_datos):
    """Copia los datos actuales como punto de partida de la demo."""
    destino = carpeta_inicio(carpeta_datos)
    if os.path.isdir(destino):
        shutil.rmtree(destino)
    os.makedirs(destino)
    for archivo in _archivos(carpeta_datos):
        shutil.copy2(os.path.join(carpeta_datos, archivo), destino)


def restaurar(carpeta_datos):
    """Reemplaza los datos actuales por el punto de partida de la demo."""
    origen = carpeta_inicio(carpeta_datos)
    if not hay_demo(carpeta_datos):
        raise FileNotFoundError("No hay punto de partida de la demo (ejecute generar_datos_demo.py).")
    for archivo in _archivos(carpeta_datos):
        os.remove(os.path.join(carpeta_datos, archivo))
    for archivo in _archivos(origen):
        shutil.copy2(os.path.join(origen, archivo), carpeta_datos)
