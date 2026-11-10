"""Pruebas de las reglas de negocio.

Ejecutar desde la carpeta codigo/:   python -m unittest discover pruebas -v
Cada prueba arma un edificio pequeño en una carpeta temporal, de modo que no
toca los datos de demostración.
"""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sistema import ErrorNegocio, Sistema                            # noqa: E402
from sistema.modelo import Cliente, Espacio, Estado, Plantilla, Propietario   # noqa: E402
from sistema.tiempo import hora_a_bloque as H                       # noqa: E402

LUNES = date(2026, 11, 16)
MARTES = date(2026, 11, 17)


class Base(unittest.TestCase):
    ESPACIOS = ["E01", "E02", "E05", "E18", "E27"]

    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.s = self.nuevo_sistema()
        for i, e in enumerate(self.ESPACIOS, start=1):
            self.s.repo.propietarios.append(Propietario(f"P{i:02d}", f"Dueño {i}", "-", e))
            self.s.repo.espacios.append(Espacio(e, "-1", f"P{i:02d}", True))
            for dia in range(5):
                self.s.repo.plantillas.append(Plantilla(
                    self.s.repo.nuevo_id(self.s.repo.plantillas, "PL"), e, dia, H("08:00"), H("18:00"),
                    "2026-11-01", "2027-03-31", True, "2026-10-30 10:00"))
        for i in range(1, 7):
            self.s.repo.clientes.append(Cliente(f"C{i:02d}", f"Cliente {i}", "-", f"AAAA-{i:02d}"))
        self.s.guardar()
        self.reloj("2026-11-15 10:00")      # domingo: se puede reservar para el lunes

    def tearDown(self):
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def nuevo_sistema(self):
        return Sistema(self.carpeta)

    def reloj(self, texto):
        self.s.reloj.fijar(datetime.strptime(texto, "%Y-%m-%d %H:%M"))

    def reservar(self, cliente, fecha, ini, fin):
        return self.s.cliente.reservar(cliente, fecha, H(ini), H(fin))

    def sin_superposiciones(self):
        ocupado = {}
        for g in self.s.repo.asignaciones:
            if not g.vigente or g.espacio_id == "RESPALDO":
                continue
            for b in range(g.inicio, g.fin):
                clave = (g.espacio_id, g.fecha, b)
                self.assertNotIn(clave, ocupado, f"superposición en {clave}")
                ocupado[clave] = g.reserva_id


class TestReservas(Base):
    def test_reserva_confirmada_con_precio_por_franja(self):
        r = self.reservar("C01", LUNES, "09:00", "11:00")
        self.assertEqual(r.estado, Estado.CONFIRMADA)
        # 09:00-10:00 punta (2 x 1.875) + 10:00-11:00 valle (2 x 1.375) + cargo fijo 4.000
        self.assertEqual(r.valor_reserva, 3750 + 2750 + 4000)

    def test_rechazo_por_capacidad_respeta_colchon_beta(self):
        # 5 espacios y beta = 2: se venden como máximo 3 cupos simultáneos
        for c in ("C01", "C02", "C03"):
            self.reservar(c, LUNES, "10:00", "12:00")
        with self.assertRaises(ErrorNegocio) as ctx:
            self.reservar("C04", LUNES, "11:00", "13:00")
        self.assertEqual(ctx.exception.codigo, "SIN_CAPACIDAD")
        self.assertEqual(self.s.repo.solicitudes_rechazadas[-1].motivo, "SIN_CAPACIDAD")
        self.reservar("C04", LUNES, "12:00", "14:00")      # tras la liberación del bloque sí cabe

    def test_rechazo_por_anticipacion(self):
        self.reloj("2026-11-16 08:00")
        with self.assertRaises(ErrorNegocio) as ctx:
            self.reservar("C01", LUNES, "10:00", "12:00")
        self.assertEqual(ctx.exception.codigo, "ANTICIPACION")

    def test_rechazo_fuera_de_ventana(self):
        with self.assertRaises(ErrorNegocio) as ctx:
            self.reservar("C01", LUNES, "20:00", "22:00")
        self.assertEqual(ctx.exception.codigo, "FUERA_DE_VENTANA")

    def test_un_cliente_no_superpone_reservas(self):
        self.reservar("C01", LUNES, "09:00", "12:00")
        with self.assertRaises(ErrorNegocio) as ctx:
            self.reservar("C01", LUNES, "11:00", "13:00")
        self.assertEqual(ctx.exception.codigo, "SUPERPOSICION")

    def test_cancelacion_gratis_y_tardia(self):
        a = self.reservar("C01", MARTES, "09:00", "11:00")
        b = self.reservar("C02", MARTES, "10:00", "12:00")
        self.reloj("2026-11-16 18:00")                       # 15 h antes de a
        self.assertEqual(self.s.cliente.cancelar("C01", a.id)["cobro"], 0)
        self.reloj("2026-11-17 06:00")                       # 4 h antes de b
        self.assertEqual(self.s.cliente.cancelar("C02", b.id)["cobro"], round(b.valor_reserva * 0.5))
        self.assertEqual(b.estado, Estado.CANCELADA)

    def test_no_se_cancela_una_reserva_ajena_ni_finalizada(self):
        r = self.reservar("C01", MARTES, "09:00", "11:00")
        with self.assertRaises(ErrorNegocio):
            self.s.cliente.cancelar("C02", r.id)
        self.s.cliente.cancelar("C01", r.id)
        with self.assertRaises(ErrorNegocio) as ctx:
            self.s.cliente.cancelar("C01", r.id)
        self.assertEqual(ctx.exception.codigo, "ESTADO")


class TestAsignacion(Base):
    def test_asignacion_cubre_todo_y_sin_superposicion(self):
        for c, (a, b) in zip(("C01", "C02", "C03"), [("08:00", "18:00"), ("09:00", "13:00"),
                                                      ("12:00", "17:00")]):
            self.reservar(c, LUNES, a, b)
        self.s.admin.asignar_pendientes(LUNES)
        for r in self.s.repo.reservas:
            self.assertEqual(self.s.pool.rangos_sin_asignar(r), [])
        self.sin_superposiciones()

    def test_reasignar_rechaza_espacio_ocupado_y_no_liberado(self):
        r1 = self.reservar("C01", LUNES, "09:00", "12:00")
        r2 = self.reservar("C02", LUNES, "09:00", "12:00")
        self.s.admin.asignar_manual(r1.id, "E01")
        self.s.admin.asignar_manual(r2.id, "E02")
        with self.assertRaises(ErrorNegocio) as ctx:
            self.s.admin.reasignar(r2.id, "E01")
        self.assertEqual(ctx.exception.codigo, "SUPERPOSICION")
        self.reloj("2026-11-15 11:00")
        self.s.propietario.bloquear("P03", LUNES, H("08:00"), H("18:00"))
        with self.assertRaises(ErrorNegocio) as ctx:
            self.s.admin.reasignar(r2.id, "E05")
        self.assertEqual(ctx.exception.codigo, "NO_DISPONIBLE")
        resultado = self.s.admin.reasignar(r2.id, "E18", H("10:00"), H("12:00"))
        self.assertEqual(resultado["origen"], ["E02"])
        self.assertEqual(self.s.pool.espacio_en(r2, H("09:30")), "E02")
        self.assertEqual(self.s.pool.espacio_en(r2, H("10:00")), "E18")
        self.sin_superposiciones()


class TestPropietario(Base):
    def preparar_en_curso(self):
        r = self.reservar("C01", LUNES, "09:00", "17:00")
        self.s.admin.asignar_manual(r.id, "E01")
        self.reloj("2026-11-16 09:00")
        self.s.admin.registrar_recepcion(r.id)
        return r

    def test_bloqueo_sin_aviso_genera_traslado_forzado(self):
        r = self.preparar_en_curso()
        self.reloj("2026-11-16 13:10")
        resultado = self.s.propietario.bloquear("P01", LUNES, H("13:00"), H("18:00"))
        self.assertEqual(resultado["traslados"][0]["tipo"], "TRASLADO_FORZADO")
        self.assertNotEqual(self.s.pool.espacio_en(r, H("13:00")), "E01")
        self.assertIn("REGRESO_CON_ESPACIO_OCUPADO", [e.tipo for e in self.s.repo.eventos])
        self.assertEqual(self.s.pool.rangos_sin_asignar(r), [])
        self.sin_superposiciones()

    def test_bloqueo_con_aviso_genera_traslado_preventivo(self):
        r = self.preparar_en_curso()
        self.reloj("2026-11-16 12:30")
        resultado = self.s.propietario.bloquear("P01", LUNES, H("13:00"), H("18:00"))
        self.assertEqual(resultado["aviso_min"], 30)
        self.assertEqual(resultado["traslados"][0]["tipo"], "TRASLADO_PREVENTIVO")
        self.assertNotIn("REGRESO_CON_ESPACIO_OCUPADO", [e.tipo for e in self.s.repo.eventos])
        self.assertEqual(self.s.pool.espacio_en(r, H("12:30")), "E01")

    def test_desborde_envia_al_convenio_de_respaldo(self):
        r = self.preparar_en_curso()
        self.reloj("2026-11-16 10:00")
        for p in ("P02", "P03", "P04", "P05"):
            self.s.propietario.bloquear(p, LUNES, H("10:00"), H("18:00"))
        resultado = self.s.propietario.bloquear("P01", LUNES, H("10:00"), H("18:00"))
        self.assertEqual(resultado["traslados"][0]["plan"][0][0], "RESPALDO")
        self.assertTrue(resultado["alertas"])
        self.assertIn("DESBORDE", [e.tipo for e in self.s.repo.eventos])
        self.assertEqual(r.estado, Estado.EN_CURSO)     # la reserva se cumple igual

    def test_no_se_bloquea_lo_que_no_estaba_cedido(self):
        with self.assertRaises(ErrorNegocio) as ctx:
            self.s.propietario.bloquear("P01", LUNES, H("19:00"), H("21:00"))
        self.assertEqual(ctx.exception.codigo, "SIN_CAMBIOS")

    def test_liberar_agrega_capacidad(self):
        self.assertEqual(self.s.pool.capacidad(LUNES, H("19:00")), 0)
        self.s.propietario.liberar("P01", LUNES, H("18:00"), H("21:00"))
        self.assertEqual(self.s.pool.capacidad(LUNES, H("19:00")), 1)

    def test_plantilla_reemplaza_semana_y_reubica(self):
        r = self.reservar("C01", MARTES, "09:00", "17:00")
        self.s.admin.asignar_manual(r.id, "E01")
        resultado = self.s.propietario.definir_plantilla("P01", [0, 2, 4], H("08:00"), H("12:00"),
                                                         LUNES, date(2026, 12, 31))
        self.assertFalse(self.s.pool.disponible("E01", MARTES, H("10:00")))       # martes ya no se cede
        self.assertTrue(self.s.pool.disponible("E01", date(2026, 11, 18), H("10:00")))
        self.assertTrue(self.s.pool.disponible("E01", date(2027, 1, 5), H("15:00")))  # tramo posterior
        self.assertEqual(resultado["traslados"][0]["tipo"], "REPLANIFICACION")
        self.assertNotEqual(self.s.pool.espacio_en(r, H("10:00")), "E01")
        self.sin_superposiciones()

    def test_plantilla_no_es_retroactiva(self):
        with self.assertRaises(ErrorNegocio) as ctx:
            self.s.propietario.definir_plantilla("P01", [0], H("08:00"), H("12:00"),
                                                 date(2026, 11, 15), date(2026, 12, 31))
        self.assertEqual(ctx.exception.codigo, "ANTICIPACION")


class TestSesiones(Base):
    def test_no_presentacion_respeta_tolerancia_y_cobra_50(self):
        r = self.reservar("C01", LUNES, "09:00", "12:00")
        self.s.admin.asignar_automatico(r.id)
        self.reloj("2026-11-16 09:20")
        with self.assertRaises(ErrorNegocio):
            self.s.admin.registrar_no_presentacion(r.id)
        self.reloj("2026-11-16 09:31")
        resultado = self.s.admin.registrar_no_presentacion(r.id)
        self.assertEqual(resultado["cobro"], round(r.valor_reserva * 0.5))
        self.assertEqual(self.s.pool.segmentos_de(r), [])        # el cupo vuelve al pool

    def test_exceso_se_cobra_por_bloque_iniciado_con_recargo(self):
        r = self.reservar("C01", LUNES, "09:00", "12:00")
        self.reloj("2026-11-16 08:50")
        self.s.admin.registrar_recepcion(r.id)                   # asigna al recibir
        self.reloj("2026-11-16 12:40")
        resultado = self.s.admin.registrar_entrega(r.id)
        self.assertEqual(resultado["exceso_bloques"], 2)
        self.assertEqual(r.valor_cobrado, r.valor_reserva + round((1875 * 0 + 1375 * 2) * 1.5))
        self.assertEqual(r.estado, Estado.FINALIZADA)

    def test_liberacion_anticipada_cobra_lo_usado(self):
        r = self.reservar("C01", LUNES, "10:00", "16:00")
        self.reloj("2026-11-16 10:00")
        self.s.admin.registrar_recepcion(r.id)
        self.reloj("2026-11-16 11:10")
        resultado = self.s.cliente.liberar_anticipadamente("C01", r.id)
        self.assertEqual(resultado["cobro"], 4000 + 3 * 1375)     # 10:00, 10:30 y 11:00 (en curso)
        self.assertEqual(self.s.pool.ocupante(self.s.pool.segmentos_de(r)[-1].espacio_id,
                                              LUNES, H("12:00")), None)

    def test_recepcion_fuera_de_plazo(self):
        r = self.reservar("C01", LUNES, "10:00", "12:00")
        self.reloj("2026-11-16 09:00")
        with self.assertRaises(ErrorNegocio) as ctx:
            self.s.admin.registrar_recepcion(r.id)
        self.assertEqual(ctx.exception.codigo, "PLAZO")


class TestAbono(Base):
    def test_valor_del_abono(self):
        cot = self.s.cliente.cotizar_abono("C01", 2026, 12)
        self.assertEqual(cot.valor_dia, 22190)          # 21.400 x 0,85 + 4.000 (informe: 443.800 / 20)
        self.assertEqual(len(cot.dias), 23)
        abono, reservas = self.s.cliente.contratar_abono("C01", 2026, 12)
        self.assertEqual(abono.valor, 22190 * 23)
        self.assertTrue(all(r.producto == "A" for r in reservas))

    def test_abono_rechazado_si_un_dia_no_tiene_cupo(self):
        self.reloj("2026-11-20 10:00")
        for p in ("P01", "P02", "P03"):
            self.s.propietario.bloquear(p, date(2026, 12, 9), H("08:00"), H("18:00"))
        with self.assertRaises(ErrorNegocio) as ctx:
            self.s.cliente.contratar_abono("C01", 2026, 12)
        self.assertEqual(ctx.exception.codigo, "SIN_CAPACIDAD")
        self.assertEqual(self.s.repo.abonos, [])

    def test_abono_mes_en_curso_rechazado(self):
        with self.assertRaises(ErrorNegocio) as ctx:
            self.s.cliente.contratar_abono("C01", 2026, 11)
        self.assertEqual(ctx.exception.codigo, "ANTICIPACION")


class TestDistribucion(Base):
    def test_reparto_del_mes(self):
        a = self.reservar("C01", LUNES, "09:00", "11:00")
        b = self.reservar("C02", MARTES, "10:00", "12:00")
        self.reloj("2026-11-17 06:00")
        self.s.cliente.cancelar("C02", b.id)                         # tardía: cobra 50 %
        r = self.s.admin.distribucion_mes(2026, 11)
        self.assertEqual(r["ingreso"], a.valor_reserva + round(b.valor_reserva * 0.5))
        self.assertEqual(r["propietarios"], 5 * 10 * 21 * 1000)     # 5 espacios, 10 h, 21 días
        self.assertEqual(r["margen"], r["ingreso"] - r["propietarios"] - 800000 - 3600000)


class TestPersistencia(Base):
    def test_datos_sobreviven_al_reinicio(self):
        r = self.reservar("C01", LUNES, "09:00", "12:00")
        self.s.admin.asignar_manual(r.id, "E18")
        self.s.cliente.cancelar("C01", r.id, "prueba")
        otra = self.reservar("C02", LUNES, "10:00", "11:00")
        recargado = self.nuevo_sistema()
        self.assertEqual(recargado.buscar_reserva(r.id).estado, Estado.CANCELADA)
        self.assertEqual(recargado.buscar_reserva(otra.id).inicio, H("10:00"))
        self.assertEqual(recargado.ahora(), datetime(2026, 11, 15, 10, 0))
        self.assertEqual(len(recargado.repo.eventos), len(self.s.repo.eventos))
        nuevo = recargado.cliente.reservar("C03", LUNES, H("09:00"), H("10:00"))
        self.assertNotIn(nuevo.id, (r.id, otra.id))                   # los ids continúan


if __name__ == "__main__":
    unittest.main()
