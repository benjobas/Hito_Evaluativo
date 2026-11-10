"""Manejo del tiempo: bloques de 30 minutos, fechas y reloj del sistema.

Un día se divide en 48 bloques numerados desde 0 (00:00) hasta 47 (23:30).
Un período [inicio, fin) se expresa con dos índices de bloque; fin = 42
equivale a las 21:00.
"""
import json
import os
from datetime import date, datetime, time, timedelta

from . import config

DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
DIAS_CORTOS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MIN_BLOQUE = config.MINUTOS_BLOQUE


def hora_a_bloque(texto):
    """'09:30' -> 19. Solo acepta horas en punto o y media."""
    texto = str(texto).strip()
    try:
        h, m = texto.split(":")
        h, m = int(h), int(m)
    except ValueError:
        raise ValueError(f"Hora inválida '{texto}'. Use el formato HH:MM.")
    if not 0 <= h <= 24 or m not in (0, 30) or (h == 24 and m != 0):
        raise ValueError(f"Hora inválida '{texto}'. Los bloques son de 30 minutos (HH:00 o HH:30).")
    return h * 2 + m // 30


def bloque_a_hora(bloque):
    """19 -> '09:30'."""
    return f"{bloque // 2:02d}:{(bloque % 2) * 30:02d}"


def texto_rango(inicio, fin):
    return f"{bloque_a_hora(inicio)}-{bloque_a_hora(fin)}"


def inicio_bloque(fecha, bloque):
    """Momento (datetime) en que comienza el bloque de una fecha."""
    return datetime.combine(fecha, time()) + timedelta(minutes=MIN_BLOQUE * bloque)


def bloque_de(momento):
    """Bloque que contiene a un momento: 09:47 -> bloque de las 09:30."""
    return (momento.hour * 60 + momento.minute) // MIN_BLOQUE


def leer_fecha(texto, hoy=None):
    t = texto.strip().lower()
    if hoy is not None and t == "hoy":
        return hoy
    if hoy is not None and t in ("mañana", "manana"):
        return hoy + timedelta(days=1)
    for formato in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(t, formato).date()
        except ValueError:
            pass
    raise ValueError(f"Fecha inválida '{texto}'. Use DD-MM-AAAA, AAAA-MM-DD, 'hoy' o 'mañana'.")


def leer_momento(texto):
    return datetime.strptime(texto.strip(), "%Y-%m-%d %H:%M")


def momento_iso(momento):
    return momento.strftime("%Y-%m-%d %H:%M")


def mostrar_fecha(fecha):
    return f"{DIAS_CORTOS[fecha.weekday()]} {fecha.strftime('%d-%m-%Y')}"


def mostrar_momento(momento):
    return f"{mostrar_fecha(momento.date())} {momento.strftime('%H:%M')}"


def dias_habiles_del_mes(anio, mes):
    dia = date(anio, mes, 1)
    dias = []
    while dia.month == mes:
        if dia.weekday() < 5:
            dias.append(dia)
        dia += timedelta(days=1)
    return dias


VENTANA_INICIO = hora_a_bloque(config.VENTANA_INICIO)
VENTANA_FIN = hora_a_bloque(config.VENTANA_FIN)
ABONO_INICIO = hora_a_bloque(config.ABONO_INICIO)
ABONO_FIN = hora_a_bloque(config.ABONO_FIN)


class Reloj:
    """Reloj del sistema.

    Por defecto entrega la hora real. Para la demostración se puede fijar una
    hora simulada, que se guarda en `reloj.json` y sobrevive al reinicio del
    programa; así se puede mostrar una cancelación tardía, una no presentación
    o un exceso de tiempo sin esperar horas reales.
    """

    def __init__(self, ruta):
        self.ruta = ruta
        self._simulado = None
        if os.path.exists(ruta):
            with open(ruta, encoding="utf-8") as f:
                valor = json.load(f).get("simulado")
            if valor:
                self._simulado = leer_momento(valor)

    @property
    def es_simulado(self):
        return self._simulado is not None

    def ahora(self):
        if self._simulado is not None:
            return self._simulado
        return datetime.now().replace(second=0, microsecond=0)

    def fijar(self, momento):
        self._simulado = momento.replace(second=0, microsecond=0)
        self._guardar()

    def avanzar(self, minutos):
        self.fijar(self.ahora() + timedelta(minutes=minutos))

    def usar_reloj_real(self):
        self._simulado = None
        self._guardar()

    def _guardar(self):
        os.makedirs(os.path.dirname(self.ruta) or ".", exist_ok=True)
        with open(self.ruta, "w", encoding="utf-8") as f:
            json.dump({"simulado": momento_iso(self._simulado) if self._simulado else None}, f)
