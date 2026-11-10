"""Motor de colocación (Entrega 1, política de oferta, nivel 3).

Decide en qué espacio va cada vehículo y cuándo moverlo:
  1. En cada bloque mira los espacios libres.
  2. Para cada uno calcula su "racha segura": cuántos bloques seguidos puede
     quedarse el vehículo allí mientras la supervivencia s_i(t) sea >= theta
     (es decir, mientras sea poco probable que el propietario regrese).
  3. Elige el espacio con la racha más larga; si hay empate, el de mayor s_i(t).
  4. Cuando la racha termina, vuelve al paso 1: si el mejor espacio es otro,
     el plan incluye un traslado preventivo.
  5. Si en un bloque no queda ningún espacio libre, ese tramo se envía al
     convenio de respaldo con la playa vecina (desborde del pool).

El resultado es un plan: lista de tramos (espacio, inicio, fin).
"""
from . import config


class MotorColocacion:
    def __init__(self, pool, supervivencia, theta):
        self.pool = pool
        self.sup = supervivencia
        self.theta = theta

    def racha_segura(self, espacio_id, fecha, bloque, hasta, reserva_id):
        """Bloques consecutivos desde `bloque` en que el vehículo puede seguir
        en el espacio sin necesitar un traslado preventivo."""
        largo = 1
        while bloque + largo < hasta:
            siguiente = bloque + largo
            if not self.pool.libre(espacio_id, fecha, siguiente, reserva_id):
                break                                   # el espacio deja de estar libre
            if self.sup.s(espacio_id, siguiente - 1) < self.theta:
                break                                   # riesgo de que vuelva el propietario
            largo += 1
        return largo

    def mejor_espacio(self, fecha, bloque, hasta, reserva_id):
        """Devuelve (espacio, largo) para el bloque, o (None, 0) si no hay libres."""
        mejor, mejor_largo, mejor_s = None, 0, -1.0
        for espacio_id in self.pool.ids_espacios():
            if not self.pool.libre(espacio_id, fecha, bloque, reserva_id):
                continue
            largo = self.racha_segura(espacio_id, fecha, bloque, hasta, reserva_id)
            s = self.sup.s(espacio_id, bloque)
            if largo > mejor_largo or (largo == mejor_largo and s > mejor_s):
                mejor, mejor_largo, mejor_s = espacio_id, largo, s
        return mejor, mejor_largo

    def hay_espacio_libre(self, fecha, bloque, reserva_id):
        for espacio_id in self.pool.ids_espacios():
            if self.pool.libre(espacio_id, fecha, bloque, reserva_id):
                return True
        return False

    def planificar(self, fecha, desde, hasta, reserva_id):
        """Plan [(espacio, inicio, fin), ...] que cubre el período [desde, hasta)."""
        plan = []
        b = desde
        while b < hasta:
            espacio, largo = self.mejor_espacio(fecha, b, hasta, reserva_id)
            if espacio is None:
                # Desborde: se cuentan los bloques seguidos sin ningún espacio libre
                espacio, largo = config.ESPACIO_RESPALDO, 1
                while b + largo < hasta and not self.hay_espacio_libre(fecha, b + largo, reserva_id):
                    largo += 1
            ultimo = plan[-1] if plan else None
            if ultimo and ultimo[0] == espacio and ultimo[2] == b:
                plan[-1] = (espacio, ultimo[1], b + largo)    # sigue en el mismo espacio
            else:
                plan.append((espacio, b, b + largo))
            b += largo
        return plan

    def candidatos_completos(self, fecha, desde, hasta, reserva_id):
        """Espacios libres durante todo [desde, hasta), del más al menos estable.
        Devuelve [(espacio, supervivencia promedio), ...]."""
        candidatos = []
        for espacio_id in self.pool.ids_espacios():
            libre_todo = True
            for b in range(desde, hasta):
                if not self.pool.libre(espacio_id, fecha, b, reserva_id):
                    libre_todo = False
                    break
            if libre_todo:
                candidatos.append((espacio_id, self.sup.promedio(espacio_id, desde, hasta)))
        candidatos.sort(key=lambda par: par[1], reverse=True)
        return candidatos
