"""Genera los datos de demostración en la carpeta datos/.

No escribe filas a mano: crea propietarios, espacios y plantillas a partir de
los horarios reales del dataset (analisis/resultados/08_horarios_propietarios)
y luego simula dos semanas de operación llamando a los mismos servicios que
usa la consola, con el reloj del sistema avanzando. Así el historial queda
coherente con las reglas de negocio y sirve como base para la Entrega 3.

Uso:  python generar_datos_demo.py
"""
import csv
import os
import random
import shutil
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sistema import ErrorNegocio, Sistema                       # noqa: E402
from sistema.modelo import Cliente, Espacio, Plantilla, Propietario   # noqa: E402
from sistema.tiempo import (VENTANA_FIN, VENTANA_INICIO, bloque_de, hora_a_bloque,   # noqa: E402
                            inicio_bloque, momento_iso)

BASE = os.path.dirname(os.path.abspath(__file__))
CARPETA_DATOS = os.path.join(BASE, "datos")

# Espacios incorporados al piloto (nivel -1) y sus propietarios.
ESPACIOS = ["E01", "E02", "E05", "E06", "E10", "E11", "E16", "E17", "E18",
            "E21", "E27", "E29", "E31", "E39", "E46"]
PROPIETARIOS = ["Carolina Muñoz", "Jorge Rojas", "Paula Soto", "Andrés Contreras",
                "Valentina Díaz", "Rodrigo Pérez", "Camila Fuentes", "Matías Araya",
                "Francisca Silva", "Felipe Morales", "Daniela Castillo", "Ignacio Reyes",
                "Constanza Torres", "Sebastián Flores", "Javiera Espinoza"]
CLIENTES = [("Ana Gómez", "KXTR-21"), ("Luis Herrera", "LBCP-48"), ("Marta Vidal", "JJZK-73"),
            ("Pedro Salinas", "HSWD-12"), ("Sofía Navarro", "PFRG-90"), ("Tomás Bravo", "RTYL-35"),
            ("Elena Pizarro", "GHKB-64"), ("Diego Cáceres", "LPSV-27"), ("Rosa Medina", "KDFT-58"),
            ("Hernán Vega", "JRWX-41")]

INICIO_PILOTO = date(2026, 11, 2)
FIN_VIGENCIA = date(2027, 3, 31)
AHORA_FINAL = datetime(2026, 11, 16, 9, 15)


def horarios_dataset():
    ruta = os.path.join(BASE, "datos_base", "horarios_propietarios.csv")
    with open(ruta, encoding="utf-8-sig") as f:
        return {fila["Espacio"]: (fila["Salida_mediana"], fila["Regreso_p10_hora"])
                for fila in csv.DictReader(f)}


def crear_maestros(s):
    horarios = horarios_dataset()
    creado = momento_iso(datetime(2026, 10, 26, 9, 0))
    for i, (espacio_id, nombre) in enumerate(zip(ESPACIOS, PROPIETARIOS), start=1):
        pid = f"P{i:02d}"
        s.repo.propietarios.append(Propietario(pid, nombre, f"+56 9 {7000 + i:04d} {1000 + 37 * i:04d}",
                                              espacio_id))
        s.repo.espacios.append(Espacio(espacio_id, "-1", pid, True))
        salida, regreso = horarios[espacio_id]
        inicio = max(hora_a_bloque(salida), VENTANA_INICIO)
        fin = min(hora_a_bloque(regreso), VENTANA_FIN)
        for dia in range(5):
            s.repo.plantillas.append(Plantilla(
                s.repo.nuevo_id(s.repo.plantillas, "PL"), espacio_id, dia, inicio, fin,
                INICIO_PILOTO.isoformat(), FIN_VIGENCIA.isoformat(), True, creado))
    for i, (nombre, patente) in enumerate(CLIENTES, start=1):
        s.repo.clientes.append(Cliente(f"C{i:02d}", nombre, f"+56 9 {8100 + i:04d} {2200 + 53 * i:04d}",
                                      patente))
    s.guardar()


def dias_habiles(desde, hasta):
    d = desde
    while d <= hasta:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def construir_agenda(rng):
    """Lista de acciones (momento, orden, accion, datos) de la historia simulada."""
    agenda = []
    inicios = ["08:00", "08:30", "09:00", "09:30", "10:00", "11:00", "13:00", "14:00", "15:00"]
    duraciones = [4, 6, 8, 10, 12, 16, 18]

    # Abono del Producto A contratado en octubre para todo noviembre
    agenda.append((datetime(2026, 10, 28, 11, 0), 0, "abono", ("C10", 2026, 11)))

    # Semanas del 2 al 13 de noviembre: demanda aleatoria del Producto B
    for dia in dias_habiles(date(2026, 11, 2), date(2026, 11, 13)):
        for cid in [f"C{i:02d}" for i in range(1, 10)]:
            if rng.random() > 0.75:
                continue
            ini = hora_a_bloque(rng.choice(inicios))
            fin = min(ini + rng.choice(duraciones), VENTANA_FIN)
            anticip = rng.choice([1, 1, 2, 3])
            creado = datetime.combine(dia - timedelta(days=anticip), datetime.min.time()) + \
                timedelta(hours=rng.randint(9, 21))
            agenda.append((creado, 1, "reservar", (cid, dia, ini, fin, rng.random())))
        # dos regresos anticipados de propietarios por día
        for _ in range(2):
            momento = datetime.combine(dia, datetime.min.time()) + timedelta(
                hours=rng.randint(11, 16), minutes=rng.choice([0, 10, 20, 40]))
            aviso = rng.choice([0, 0, 30, 45])        # 0 = vuelve sin avisar
            agenda.append((momento, 3, "regreso", (rng.choice(ESPACIOS), aviso)))
        agenda.append((datetime.combine(dia, datetime.min.time()) + timedelta(hours=7), 2,
                       "asignar", dia))

    # Reservas guionadas del lunes 16 y martes 17 (estado actual de la demo)
    guion_16 = [("C01", "08:00", "13:00"), ("C02", "08:30", "18:00"), ("C03", "08:30", "12:00"),
                ("C04", "10:00", "15:00"), ("C05", "13:00", "19:00"), ("C06", "09:00", "17:30"),
                ("C07", "14:00", "20:00"), ("C08", "11:00", "16:00")]
    guion_17 = [("C01", "09:00", "18:00"), ("C02", "08:00", "12:00"), ("C03", "13:00", "17:00"),
                ("C04", "10:00", "14:00"), ("C09", "08:30", "19:30")]
    for k, (cid, a, b) in enumerate(guion_16):
        agenda.append((datetime(2026, 11, 13, 10, k), 1, "reservar_fija",
                       (cid, date(2026, 11, 16), hora_a_bloque(a), hora_a_bloque(b))))
    for k, (cid, a, b) in enumerate(guion_17):
        agenda.append((datetime(2026, 11, 13, 11, k), 1, "reservar_fija",
                       (cid, date(2026, 11, 17), hora_a_bloque(a), hora_a_bloque(b))))
    agenda.append((datetime(2026, 11, 16, 7, 0), 2, "asignar", date(2026, 11, 16)))
    for cid, hora in (("C01", "07:50"), ("C02", "08:20"), ("C06", "08:55")):
        agenda.append((datetime.combine(date(2026, 11, 16), datetime.strptime(hora, "%H:%M").time()),
                       4, "recibir_cliente", (cid, date(2026, 11, 16))))
    # el abono de C10 del día 16 se recibe a las 08:45
    agenda.append((datetime(2026, 11, 16, 8, 45), 4, "recibir_cliente", ("C10", date(2026, 11, 16))))
    return agenda


def simular(s, rng):
    agenda = construir_agenda(rng)
    pendientes_cierre = []      # (momento, orden, accion, datos) generadas al reservar
    contador = {"ok": 0, "rechazos": 0, "omitidas": 0}

    def programar_cierre(reserva, dado):
        """Decide el desenlace de una reserva: cancelación, no-show, exceso..."""
        comienzo = inicio_bloque(reserva.dia(), reserva.inicio)
        termino = inicio_bloque(reserva.dia(), reserva.fin)
        if dado < 0.05:
            pendientes_cierre.append((comienzo - timedelta(hours=20), 5, "cancelar", reserva.id))
            return
        if dado < 0.09:
            pendientes_cierre.append((comienzo - timedelta(hours=3), 5, "cancelar", reserva.id))
            return
        if dado < 0.13:
            pendientes_cierre.append((comienzo + timedelta(minutes=45), 5, "no_show", reserva.id))
            return
        pendientes_cierre.append((comienzo - timedelta(minutes=rng.choice([0, 5, 10, 20])), 4,
                                  "recibir", reserva.id))
        if dado < 0.25:
            salida = termino + timedelta(minutes=rng.choice([10, 20, 35, 50]))
        elif dado < 0.35:
            salida = termino - timedelta(minutes=rng.choice([40, 70, 100]))
            salida = max(salida, comienzo + timedelta(minutes=20))
        else:
            salida = termino - timedelta(minutes=rng.choice([0, 0, 5, 10]))
        pendientes_cierre.append((salida, 6, "entregar", reserva.id))

    while agenda or pendientes_cierre:
        agenda += pendientes_cierre
        pendientes_cierre = []
        agenda.sort(key=lambda x: (x[0], x[1]))
        momento, _, accion, datos = agenda.pop(0)
        if momento > AHORA_FINAL:
            continue
        s.reloj.fijar(momento)
        try:
            if accion == "abono":
                s.cliente.contratar_abono(*datos)
                for r in s.repo.reservas:
                    if r.producto == "A" and r.dia() < date(2026, 11, 16):
                        pendientes_cierre.append((inicio_bloque(r.dia(), r.inicio) - timedelta(minutes=10),
                                                  4, "recibir", r.id))
                        pendientes_cierre.append((inicio_bloque(r.dia(), r.fin), 6, "entregar", r.id))
            elif accion == "reservar":
                cid, dia, ini, fin, dado = datos
                programar_cierre(s.cliente.reservar(cid, dia, ini, fin), dado)
            elif accion == "reservar_fija":
                s.cliente.reservar(*datos)
            elif accion == "asignar":
                s.admin.asignar_pendientes(datos)
            elif accion == "recibir":
                s.admin.registrar_recepcion(datos)
            elif accion == "recibir_cliente":
                cid, dia = datos
                for r in s.repo.reservas:
                    if r.cliente_id == cid and r.dia() == dia and r.esta_activa():
                        s.admin.registrar_recepcion(r.id)
            elif accion == "entregar":
                s.admin.registrar_entrega(datos)
            elif accion == "cancelar":
                reserva = s.buscar_reserva(datos)
                s.cliente.cancelar(reserva.cliente_id, reserva.id, "Cambio de planes")
            elif accion == "no_show":
                s.admin.registrar_no_presentacion(datos)
            elif accion == "regreso":
                espacio_id, aviso = datos
                propietario = s.pool.espacio(espacio_id).propietario_id
                desde = bloque_de(momento + timedelta(minutes=aviso))
                s.propietario.bloquear(propietario, momento.date(), desde, VENTANA_FIN,
                                       "Regreso anticipado" if aviso == 0 else "Aviso de regreso")
            contador["ok"] += 1
        except ErrorNegocio as e:
            if e.codigo in ("SIN_CAPACIDAD", "SUPERPOSICION", "ANTICIPACION"):
                contador["rechazos"] += 1
            else:
                contador["omitidas"] += 1
    s.reloj.fijar(AHORA_FINAL)
    s.guardar()
    return contador


def main(confirmar=True):
    if os.path.exists(CARPETA_DATOS) and os.listdir(CARPETA_DATOS):
        if confirmar:
            respuesta = input("Se borrarán los datos actuales de datos/. ¿Continuar? (s/n): ")
            if respuesta.strip().lower() != "s":
                print("Cancelado.")
                return
        shutil.rmtree(CARPETA_DATOS)
    s = Sistema(CARPETA_DATOS)
    s.guardado_automatico = False
    crear_maestros(s)
    contador = simular(s, random.Random(2026))
    s.repo.guardar()
    print(f"Datos generados en {CARPETA_DATOS}")
    print(f"  espacios: {len(s.repo.espacios)}  clientes: {len(s.repo.clientes)}  "
          f"reservas: {len(s.repo.reservas)}  eventos: {len(s.repo.eventos)}  "
          f"solicitudes rechazadas: {len(s.repo.solicitudes_rechazadas)}")
    print(f"  operaciones simuladas: {contador['ok']} correctas, {contador['rechazos']} rechazadas "
          f"por reglas de negocio, {contador['omitidas']} omitidas")
    print(f"  reloj del sistema fijado en {AHORA_FINAL:%d-%m-%Y %H:%M} (lunes)")


if __name__ == "__main__":
    main(confirmar="--si" not in sys.argv)
