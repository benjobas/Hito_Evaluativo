"""Pruebas del punto de partida de la demo (sistema/demo.py).

Ejecutar desde la carpeta codigo/:   python -m unittest discover pruebas -v
"""
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_reglas import LUNES, Base                                     # noqa: E402
from sistema import Sistema, demo                                       # noqa: E402

INICIO = datetime(2026, 11, 15, 10, 0)          # reloj que deja Base.setUp


class TestDemo(Base):
    def test_sin_punto_de_partida_rige_la_hora_real(self):
        self.s.reloj.usar_reloj_real()
        s = Sistema(self.carpeta)
        self.assertFalse(s.es_demo)
        self.assertFalse(s.reloj.es_simulado)

    def test_arranca_en_el_momento_de_la_demo(self):
        demo.guardar_inicio(self.carpeta)
        self.s.reloj.usar_reloj_real()                  # alguien volvió a la hora real
        s = Sistema(self.carpeta)
        self.assertTrue(s.es_demo)
        self.assertEqual(s.ahora(), INICIO)

    def test_respeta_un_reloj_ya_fijado(self):
        demo.guardar_inicio(self.carpeta)
        self.reloj("2026-11-16 12:30")
        self.assertEqual(Sistema(self.carpeta).ahora(), datetime(2026, 11, 16, 12, 30))

    def test_reiniciar_descarta_lo_registrado_y_vuelve_el_reloj(self):
        demo.guardar_inicio(self.carpeta)
        reservas_antes = len(self.s.repo.reservas)
        version = self.s.version
        self.reservar("C01", LUNES, "08:00", "12:00")
        self.reloj("2026-11-16 15:00")
        self.s.reiniciar_demo()
        self.assertEqual(len(self.s.repo.reservas), reservas_antes)
        self.assertEqual(self.s.ahora(), INICIO)
        self.assertGreater(self.s.version, version)     # el dashboard recalcula
        # y lo restaurado quedó en disco: otro proceso ve lo mismo
        self.assertEqual(len(Sistema(self.carpeta).repo.reservas), reservas_antes)

    def test_reiniciar_sin_punto_de_partida_falla(self):
        with self.assertRaises(FileNotFoundError):
            self.s.reiniciar_demo()


if __name__ == "__main__":
    unittest.main()
