"""Pruebas de los indicadores del dashboard.

Ejecutar desde la carpeta codigo/:   python -m unittest discover pruebas -v
Usan el mismo edificio pequeño que test_reglas: 5 espacios cedidos de lunes a
viernes de 08:00 a 18:00 (20 bloques de 30 min dentro de la ventana).
"""
import os
import sys
import unittest
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_reglas import LUNES, MARTES, Base                            # noqa: E402
from sistema.modelo import Estado                                       # noqa: E402
from sistema.tiempo import VENTANA_FIN, VENTANA_INICIO                  # noqa: E402
from sistema.tiempo import hora_a_bloque as H                          # noqa: E402

OFERTA_DIA_H = 5 * 20 * 0.5          # 5 espacios x 20 bloques x 0,5 h = 50 h


class TestIndicadores(Base):
    def kpi(self, clave, desde=LUNES, hasta=LUNES, **filtros):
        """KPI mirado desde el último día del período: los KPI solo cuentan días
        ya operados, y las reservas de prueba se hacen el domingo anterior."""
        antes = self.s.ahora()
        if self.s.hoy() < hasta:
            self.s.reloj.fijar(datetime.combine(hasta, datetime.min.time()))
        try:
            return self.s.indicadores.calcular(desde, hasta, **filtros)["kpis"][clave]
        finally:
            self.s.reloj.fijar(antes)

    def test_capacidad_rapida_igual_a_la_del_pool(self):
        self.reloj("2026-11-16 10:00")
        self.s.propietario.bloquear("P01", LUNES, H("12:00"), H("15:00"))
        for fecha in (LUNES, MARTES, date(2026, 11, 21)):
            esperado = [self.s.pool.capacidad(fecha, b) for b in range(VENTANA_INICIO, VENTANA_FIN)]
            self.assertEqual(self.s.indicadores.capacidad_dia(fecha), esperado)

    def test_utilizacion_horas_vendidas_sobre_ofrecidas(self):
        self.reservar("C01", LUNES, "08:00", "12:00")                   # 4 h
        k = self.kpi("utilizacion")
        self.assertEqual(k["denominador"], OFERTA_DIA_H)
        self.assertEqual(k["numerador"], 4)
        self.assertAlmostEqual(k["valor"], 8.0)

    def test_cancelacion_cambia_tasa_ingreso_y_utilizacion(self):
        a = self.reservar("C01", LUNES, "08:00", "12:00")
        self.reservar("C02", LUNES, "08:00", "10:00")
        ingreso_antes = self.kpi("ingresos")["valor"]
        self.assertEqual(self.kpi("cancelacion")["valor"], 0)
        self.s.cliente.cancelar("C01", a.id)                            # > 12 h antes: sin costo
        self.assertAlmostEqual(self.kpi("cancelacion")["valor"], 50.0)
        self.assertEqual(self.kpi("ingresos")["valor"], ingreso_antes - a.valor_reserva)
        self.assertEqual(self.kpi("utilizacion")["numerador"], 2)

    def test_regreso_del_propietario_es_contingencia(self):
        self.reservar("C01", LUNES, "08:00", "12:00")
        self.reloj("2026-11-16 10:00")
        self.assertEqual(self.kpi("contingencias")["valor"], 0)
        self.s.propietario.bloquear("P01", LUNES, H("10:00"), H("18:00"), "Regreso anticipado")
        k = self.kpi("contingencias")
        self.assertEqual((k["numerador"], k["denominador"]), (1, 1))
        # el bloqueo también achica la capacidad ofrecida: 16 bloques menos = 8 h
        self.assertEqual(self.kpi("utilizacion")["denominador"], OFERTA_DIA_H - 8)

    def test_bloqueo_planificado_no_es_contingencia(self):
        self.s.propietario.bloquear("P01", MARTES, H("10:00"), H("18:00"))   # avisa el domingo
        self.reloj("2026-11-17 12:00")
        self.assertEqual(self.kpi("contingencias", MARTES, MARTES)["numerador"], 0)

    def test_duracion_promedio_de_la_estadia(self):
        r = self.reservar("C01", LUNES, "08:00", "12:00")
        self.reloj("2026-11-16 07:50")
        self.s.admin.registrar_recepcion(r.id)
        self.reloj("2026-11-16 12:00")
        self.s.admin.registrar_entrega(r.id)
        self.assertEqual(r.estado, Estado.FINALIZADA)
        k = self.kpi("duracion")
        self.assertEqual(k["denominador"], 1)
        self.assertAlmostEqual(k["valor"], 4 + 10 / 60)
        self.assertEqual(k["contratada"], 4)

    def test_tasa_de_rechazo(self):
        for c in ("C01", "C02", "C03"):
            self.reservar(c, LUNES, "10:00", "12:00")
        with self.assertRaises(Exception):
            self.reservar("C04", LUNES, "11:00", "13:00")                # sin capacidad
        self.assertAlmostEqual(self.kpi("rechazo")["valor"], 25.0)

    def test_filtro_por_producto(self):
        self.reservar("C01", LUNES, "08:00", "12:00")
        self.assertEqual(self.kpi("utilizacion", producto="A")["numerador"], 0)
        self.assertEqual(self.kpi("utilizacion", producto="B")["numerador"], 4)

    def test_se_recalcula_solo_cuando_cambian_los_datos(self):
        primero = self.s.indicadores.calcular(LUNES, LUNES)
        self.assertIs(self.s.indicadores.calcular(LUNES, LUNES), primero)   # caché
        self.reservar("C01", LUNES, "08:00", "12:00")
        segundo = self.s.indicadores.calcular(LUNES, LUNES)
        self.assertIsNot(segundo, primero)
        self.assertEqual(segundo["reservas"], 1)

    def test_kpi_solo_cuentan_dias_ya_operados(self):
        lunes = self.reservar("C01", LUNES, "08:00", "12:00")
        martes = self.reservar("C02", MARTES, "08:00", "10:00")
        self.s.cliente.cancelar("C03", self.reservar("C03", MARTES, "10:00", "12:00").id)
        self.reloj("2026-11-16 07:00")                          # lunes: el martes aún no ocurre
        r = self.s.indicadores.calcular(LUNES, MARTES)
        k = r["kpis"]
        self.assertEqual((k["utilizacion"]["numerador"], k["utilizacion"]["denominador"]),
                         (4, OFERTA_DIA_H))
        self.assertEqual((k["cancelacion"]["numerador"], k["cancelacion"]["denominador"]), (0, 1))
        self.assertEqual(k["ingresos"]["valor"], lunes.valor_reserva)
        self.assertEqual(k["ingresos"]["reservado"], martes.valor_reserva)
        self.assertEqual([d["futuro"] for d in r["dias"]], [False, True])   # el gráfico sí lo muestra

    def test_cancelacion_y_rechazo_no_aplican_al_abono(self):
        self.reservar("C01", LUNES, "08:00", "12:00")
        for clave in ("cancelacion", "rechazo"):
            k = self.kpi(clave, producto="A")
            self.assertIsNone(k["valor"])
            self.assertFalse(k["aplica"])
            self.assertTrue(self.kpi(clave)["aplica"])

    def test_rangos_de_periodo(self):
        ind = self.s.indicadores
        hoy = date(2026, 11, 18)
        self.assertEqual(ind.rango("mes", hoy), (date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(ind.rango("semana", hoy), (date(2026, 11, 16), date(2026, 11, 22)))
        self.assertEqual(ind.rango("mes_anterior", hoy), (date(2026, 10, 1), date(2026, 10, 31)))
        self.assertEqual(ind.rango("mes", date(2026, 12, 7)), (date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual(ind.rango("mes_anterior", date(2027, 1, 5)), (date(2026, 12, 1), date(2026, 12, 31)))


if __name__ == "__main__":
    unittest.main()
