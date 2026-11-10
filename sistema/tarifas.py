"""Política de cobro (Entrega 1, sección 2).

Cargo fijo por sesión + tarifa horaria por franja. Como cada bloque dura
30 minutos, el precio de un bloque es la mitad de la tarifa horaria.
"""
import math

from . import config
from .tiempo import ABONO_FIN, ABONO_INICIO


class Tarifario:
    @staticmethod
    def franja(bloque):
        minutos = bloque * config.MINUTOS_BLOQUE
        if 8 * 60 <= minutos < 10 * 60 or 17 * 60 <= minutos < 20 * 60:
            return "punta"
        if 10 * 60 <= minutos < 17 * 60:
            return "valle"
        return "extendido"

    def precio_bloque_b(self, bloque):
        return config.TARIFA_B[self.franja(bloque)] // 2

    def precio_bloque_a(self, bloque):
        franja = "valle" if self.franja(bloque) == "valle" else "punta"
        return config.TARIFA_A[franja] // 2

    def cotizar_b(self, inicio, fin):
        """Devuelve (total, detalle por franja) de una custodia del Producto B."""
        detalle = {}
        for b in range(inicio, fin):
            franja = self.franja(b)
            bloques, monto = detalle.get(franja, (0, 0))
            detalle[franja] = (bloques + 1, monto + self.precio_bloque_b(b))
        total = config.CARGO_FIJO_SESION + sum(monto for _, monto in detalle.values())
        return total, detalle

    def cobro_parcial_b(self, inicio, fin_usado):
        """Liberación anticipada: cargo fijo + bloques efectivamente usados."""
        return config.CARGO_FIJO_SESION + sum(self.precio_bloque_b(b) for b in range(inicio, fin_usado))

    def recargo_exceso(self, desde, hasta):
        """Exceso de tiempo: cada bloque iniciado paga tarifa B con 50 % de recargo."""
        return round(sum(self.precio_bloque_b(b) for b in range(desde, hasta)) * (1 + config.RECARGO_EXCESO))

    def valor_dia_abono(self):
        """Valor de un día de abono: jornada 09-18 con descuento + cargo fijo."""
        custodia = sum(self.precio_bloque_a(b) for b in range(ABONO_INICIO, ABONO_FIN))
        return math.floor(custodia * (1 - config.DESCUENTO_ABONO) + 0.5) + config.CARGO_FIJO_SESION
    