"""Matriz de supervivencia s_i(t) estimada en la Entrega 1.

s_i(t) = P(el espacio i sigue libre en t+1 | está libre en t), calculada sobre
los 20 días del dataset con suavizado de Laplace. El motor de colocación la
usa para preferir espacios cuyo propietario es poco probable que regrese.
"""
import csv
import os

from .tiempo import hora_a_bloque


class Supervivencia:
    def __init__(self, ruta, valor_defecto=0.5):
        self.defecto = valor_defecto
        self.valores = {}
        if not os.path.exists(ruta):
            return
        with open(ruta, newline="", encoding="utf-8-sig") as f:
            lector = csv.reader(f)
            encabezado = next(lector)
            espacios = [f"E{int(indice) + 1:02d}" for indice in encabezado[1:]]
            for fila in lector:
                bloque = hora_a_bloque(fila[0])
                for espacio, valor in zip(espacios, fila[1:]):
                    self.valores[(espacio, bloque)] = float(valor)

    def s(self, espacio_id, bloque):
        return self.valores.get((espacio_id, bloque), self.defecto)

    def promedio(self, espacio_id, inicio, fin):
        if fin <= inicio:
            return self.defecto
        return sum(self.s(espacio_id, b) for b in range(inicio, fin)) / (fin - inicio)
