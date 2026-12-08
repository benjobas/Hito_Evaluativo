"""Genera los datos de demostración en la carpeta datos/.

No escribe filas a mano: crea propietarios, espacios y plantillas a partir de
los horarios reales del dataset (analisis/resultados/08_horarios_propietarios)
y luego simula la operación llamando a los mismos servicios que usa la
consola, con el reloj del sistema avanzando. Así el historial queda coherente
con las reglas de negocio y sirve como base para la Entrega 3.

Son datos de prueba: clientes, reservas, eventos y rechazos son ficticios.
Los horarios de salida y regreso de los propietarios se toman del dataset de
20 días y definen las plantillas y, con ellas, la capacidad ofrecida d(t).

Calibración (supuestos de la Entrega 1, informe secciones 5 a 7):
  * 42 propietarios inscritos, en el orden de la curva de inscripción: es el
    número que lleva el piso del pool a 18 espacios y permite N_A = 16;
  * 16 abonados del Producto A (el cupo completo) en octubre y noviembre;
  * demanda del Producto B: 45 clientes que piden cupo el 80 % de los días
    hábiles, concentrados en horario central; el pool acepta lo que su
    capacidad permite y rechaza el resto (llenado cercano al 70 % supuesto).
La simulación cubre octubre completo (mes cerrado, comparable con el informe)
y noviembre hasta el lunes 16 a las 09:15, que es el estado de la demo. Ese
estado se copia en datos/inicio_demo/: el programa arranca en ese momento y
puede volver a él con «Reiniciar demo» (ver sistema/demo.py).

Uso:  python generar_datos_demo.py
"""
import csv
import heapq
import itertools
import math
import os
import random
import shutil
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sistema import ErrorNegocio, Sistema                       # noqa: E402
from sistema import demo                                        # noqa: E402
from sistema.modelo import Cliente, Espacio, Plantilla, Propietario   # noqa: E402
from sistema.tiempo import (VENTANA_FIN, VENTANA_INICIO, bloque_de, hora_a_bloque,   # noqa: E402
                            inicio_bloque, momento_iso)

BASE = os.path.dirname(os.path.abspath(__file__))
CARPETA_DATOS = os.path.join(BASE, "datos")

# Espacios inscritos al piloto (nivel -1): los 42 primeros de la curva de
# inscripción (analisis/resultados/05_curva_inscripcion.csv), que ordena a los
# propietarios del más regular al menos regular.
ESPACIOS = ["E18", "E05", "E16", "E28", "E12", "E27", "E11", "E24", "E50", "E19",
            "E29", "E08", "E07", "E41", "E04", "E09", "E15", "E48", "E02", "E21",
            "E49", "E01", "E30", "E10", "E13", "E47", "E17", "E06", "E20", "E14",
            "E23", "E25", "E03", "E22", "E42", "E26", "E35", "E40", "E43", "E45",
            "E46", "E31"]

NOMBRES = ["Carolina", "Jorge", "Paula", "Andrés", "Valentina", "Rodrigo", "Camila", "Matías",
           "Francisca", "Felipe", "Daniela", "Ignacio", "Constanza", "Sebastián", "Javiera",
           "Cristóbal", "Fernanda", "Nicolás", "Catalina", "Diego", "Antonia", "Benjamín",
           "Josefa", "Vicente", "Isidora"]
APELLIDOS = ["Muñoz", "Rojas", "Soto", "Contreras", "Díaz", "Pérez", "Fuentes", "Araya", "Silva",
             "Morales", "Castillo", "Reyes", "Torres", "Flores", "Espinoza", "González",
             "Rodríguez", "López", "Martínez", "Sepúlveda", "Vargas", "Herrera", "Núñez",
             "Tapia", "Medina"]

N_ABONADOS = 16                 # N_A del informe: el Producto A se coloca completo
N_CLIENTES_B = 45
PROB_SOLICITUD_B = 0.80         # probabilidad de que un cliente B pida cupo un día hábil
REGRESOS_POR_DIA = 4            # propietarios que vuelven antes de lo declarado

INICIO_PILOTO = date(2026, 10, 1)
FIN_VIGENCIA = date(2027, 3, 31)
AHORA_FINAL = datetime(2026, 11, 16, 9, 15)
ULTIMO_DIA_DEMANDA = date(2026, 11, 17)
# (año, mes, momento en que se venden los abonos de ese mes)
VENTA_ABONOS = [(2026, 10, datetime(2026, 9, 21, 10, 0)),
                (2026, 11, datetime(2026, 10, 19, 10, 0))]


def nombres(cantidad, desfase):
    """Nombres distintos y reproducibles, combinando las dos listas."""
    n = len(NOMBRES)
    return [f"{NOMBRES[(i + desfase) % n]} {APELLIDOS[(7 * i + i // n + desfase) % n]}"
            for i in range(cantidad)]


def patente(rng):
    letras = "BCDFGHJKLPRSTVWXYZ"
    return "".join(rng.choice(letras) for _ in range(4)) + f"-{rng.randint(10, 99)}"


def horarios_dataset():
    """Salida mediana y regreso p10 de cada espacio, en bloques del sistema.

    El regreso p10 viene como bloque fraccionario contado desde las 06:00; se
    redondea hacia arriba al bloque siguiente (17:42 -> 18:00), que es el
    primer bloque en que el propietario puede estar de vuelta."""
    ruta = os.path.join(BASE, "datos_base", "horarios_propietarios.csv")
    horarios = {}
    with open(ruta, encoding="utf-8-sig") as f:
        for fila in csv.DictReader(f):
            salida = hora_a_bloque(fila["Salida_mediana"])
            regreso = hora_a_bloque("06:00") + math.ceil(float(fila["Regreso_p10_bloque"]) - 1e-9)
            horarios[fila["Espacio"]] = (salida, regreso)
    return horarios


def crear_maestros(s, rng):
    horarios = horarios_dataset()
    creado = momento_iso(datetime(2026, 9, 14, 9, 0))
    for i, (espacio_id, nombre) in enumerate(zip(ESPACIOS, nombres(len(ESPACIOS), 0)), start=1):
        pid = f"P{i:02d}"
        s.repo.propietarios.append(Propietario(pid, nombre, f"+56 9 {7000 + i:04d} {1000 + 37 * i:04d}",
                                              espacio_id))
        s.repo.espacios.append(Espacio(espacio_id, "-1", pid, True))
        salida, regreso = horarios[espacio_id]
        inicio = max(salida, VENTANA_INICIO)
        fin = min(regreso, VENTANA_FIN)
        for dia in range(5):
            s.repo.plantillas.append(Plantilla(
                s.repo.nuevo_id(s.repo.plantillas, "PL"), espacio_id, dia, inicio, fin,
                INICIO_PILOTO.isoformat(), FIN_VIGENCIA.isoformat(), True, creado))
    total = N_ABONADOS + N_CLIENTES_B
    for i, nombre in enumerate(nombres(total, 11), start=1):
        s.repo.clientes.append(Cliente(f"C{i:02d}", nombre, f"+56 9 {8100 + i:04d} {2200 + 53 * i:04d}",
                                      patente(rng)))
    s.guardar()


def abonados():
    return [f"C{i:02d}" for i in range(1, N_ABONADOS + 1)]


def clientes_b():
    return [f"C{i:02d}" for i in range(N_ABONADOS + 1, N_ABONADOS + N_CLIENTES_B + 1)]


def dias_habiles(desde, hasta):
    d = desde
    while d <= hasta:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def construir_agenda(rng):
    """Lista de acciones (momento, orden, accion, datos) de la historia simulada."""
    agenda = []
    # La demanda B se concentra en horario central (informe, sección 6): llegadas
    # entre 07:30 y 14:00 y estadías de 2 a 8 horas.
    inicios = ["07:30", "08:00", "08:00", "08:30", "09:00", "09:30", "10:00", "11:00",
               "12:00", "13:00", "14:00"]
    duraciones = [4, 6, 8, 10, 12, 14, 16]              # bloques de 30 min

    # Abonos del Producto A: se venden el mes anterior, por adelantado
    for anio, mes, momento in VENTA_ABONOS:
        for k, cid in enumerate(abonados()):
            agenda.append((momento + timedelta(minutes=10 * k), 0, "abono", (cid, anio, mes)))

    # Demanda del Producto B en cada día hábil del período
    for dia in dias_habiles(INICIO_PILOTO, ULTIMO_DIA_DEMANDA):
        for cid in clientes_b():
            if rng.random() > PROB_SOLICITUD_B:
                continue
            ini = hora_a_bloque(rng.choice(inicios))
            fin = min(ini + rng.choice(duraciones), VENTANA_FIN)
            anticip = rng.choice([1, 1, 2, 3])
            creado = datetime.combine(dia - timedelta(days=anticip), datetime.min.time()) + \
                timedelta(hours=rng.randint(9, 21), minutes=rng.choice([0, 15, 30, 45]))
            agenda.append((creado, 1, "reservar", (cid, dia, ini, fin, rng.random())))
        # regresos anticipados de propietarios (prioridad del propietario)
        for _ in range(REGRESOS_POR_DIA):
            momento = datetime.combine(dia, datetime.min.time()) + timedelta(
                hours=rng.randint(11, 16), minutes=rng.choice([0, 10, 20, 40]))
            aviso = rng.choice([0, 0, 30, 45])        # 0 = vuelve sin avisar
            agenda.append((momento, 3, "regreso", (rng.choice(ESPACIOS), aviso)))
        agenda.append((datetime.combine(dia, datetime.min.time()) + timedelta(hours=7), 2,
                       "asignar", dia))
    return agenda


def simular(s, rng):
    contador = {"ok": 0, "rechazos": 0, "omitidas": 0}
    cola = []                                   # montículo ordenado por (momento, orden)
    secuencia = itertools.count()               # desempate estable

    def programar(momento, orden, accion, datos):
        heapq.heappush(cola, (momento, orden, next(secuencia), accion, datos))

    def programar_cierre_b(reserva, dado):
        """Decide el desenlace de una reserva B: cancelación, no-show, exceso..."""
        comienzo = inicio_bloque(reserva.dia(), reserva.inicio)
        termino = inicio_bloque(reserva.dia(), reserva.fin)
        if dado < 0.05:
            programar(comienzo - timedelta(hours=20), 5, "cancelar", reserva.id)
            return
        if dado < 0.09:
            programar(comienzo - timedelta(hours=3), 5, "cancelar", reserva.id)
            return
        if dado < 0.13:
            programar(comienzo + timedelta(minutes=45), 5, "no_show", reserva.id)
            return
        programar(comienzo - timedelta(minutes=rng.choice([0, 5, 10, 20])), 4, "recibir", reserva.id)
        if dado < 0.25:
            salida = termino + timedelta(minutes=rng.choice([10, 20, 35, 50]))
        elif dado < 0.35:
            salida = termino - timedelta(minutes=rng.choice([40, 70, 100]))
            salida = max(salida, comienzo + timedelta(minutes=20))
        else:
            salida = termino - timedelta(minutes=rng.choice([0, 0, 5, 10]))
        programar(salida, 6, "entregar", reserva.id)

    def programar_dia_abono(reserva):
        """Un día de abono: el abonado llega cerca de las 09:00 y retira cerca
        de las 18:00; rara vez no viene."""
        comienzo = inicio_bloque(reserva.dia(), reserva.inicio)
        termino = inicio_bloque(reserva.dia(), reserva.fin)
        if rng.random() < 0.04:
            programar(comienzo + timedelta(minutes=45), 5, "no_show", reserva.id)
            return
        programar(comienzo - timedelta(minutes=rng.choice([5, 10, 15, 25])), 4, "recibir", reserva.id)
        programar(termino + timedelta(minutes=rng.choice([-30, -10, 0, 0, 0, 0, 15])), 6,
                  "entregar", reserva.id)

    for momento, orden, accion, datos in construir_agenda(rng):
        programar(momento, orden, accion, datos)

    while cola:
        momento, _, _, accion, datos = heapq.heappop(cola)
        if momento > AHORA_FINAL:
            continue
        s.reloj.fijar(momento)
        try:
            if accion == "abono":
                _, reservas = s.cliente.contratar_abono(*datos)
                for r in reservas:
                    programar_dia_abono(r)
            elif accion == "reservar":
                cid, dia, ini, fin, dado = datos
                programar_cierre_b(s.cliente.reservar(cid, dia, ini, fin), dado)
            elif accion == "asignar":
                s.admin.asignar_pendientes(datos)
            elif accion == "recibir":
                s.admin.registrar_recepcion(datos)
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
            if e.codigo in ("SIN_CAPACIDAD", "SUPERPOSICION", "ANTICIPACION", "SIN_CUPOS"):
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
    rng = random.Random(2026)
    s = Sistema(CARPETA_DATOS)
    s.guardado_automatico = False
    crear_maestros(s, rng)
    contador = simular(s, rng)
    s.repo.guardar()
    demo.guardar_inicio(CARPETA_DATOS)  # punto de partida para reiniciar la demo
    print(f"Datos generados en {CARPETA_DATOS}")
    print(f"  espacios: {len(s.repo.espacios)}  clientes: {len(s.repo.clientes)}  "
          f"abonos: {len(s.repo.abonos)}  reservas: {len(s.repo.reservas)}  "
          f"eventos: {len(s.repo.eventos)}  "
          f"solicitudes rechazadas: {len(s.repo.solicitudes_rechazadas)}")
    print(f"  operaciones simuladas: {contador['ok']} correctas, {contador['rechazos']} rechazadas "
          f"por reglas de negocio, {contador['omitidas']} omitidas")
    octubre = s.admin.distribucion_mes(2026, 10)
    print(f"  octubre 2026 (mes cerrado): ingreso ${octubre['ingreso']:,} - propietarios "
          f"${octubre['propietarios']:,} - canon ${octubre['canon']:,} - costos ${octubre['costos']:,} "
          f"= margen ${octubre['margen']:,}".replace(",", "."))
    print(f"  reloj del sistema fijado en {AHORA_FINAL:%d-%m-%Y %H:%M} (lunes)")
    print(f"  copia de partida en {demo.carpeta_inicio(CARPETA_DATOS)} (botón «Reiniciar demo»)")


if __name__ == "__main__":
    main(confirmar="--si" not in sys.argv)
