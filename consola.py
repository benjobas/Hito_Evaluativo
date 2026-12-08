"""Interfaz de consola: menús por tipo de usuario.

La consola solo pide datos y muestra resultados. Toda regla de negocio vive
en el paquete `sistema`; si una operación no es válida, el servicio lanza
ErrorNegocio y aquí solo se informa el motivo.
"""
from datetime import date, datetime, timedelta

from sistema import ErrorNegocio
from sistema import config
from sistema.modelo import Estado
from sistema.tiempo import (DIAS_CORTOS, VENTANA_FIN, VENTANA_INICIO, bloque_a_hora, bloque_de,
                            hora_a_bloque, leer_fecha, leer_momento, mostrar_fecha,
                            mostrar_momento, texto_rango)

ANCHO = 78
LETRAS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


class Salir(Exception):
    """Fin de la entrada estándar: se cierra el programa ordenadamente."""


def numero_corto(n):
    """Número en un solo carácter para la grilla: + si es 10 o más, ! si es negativo."""
    if n < 0:
        return "!"
    if n > 9:
        return "+"
    return str(n)


def pesos(valor):
    signo = "-" if valor < 0 else ""
    return f"{signo}${abs(valor):,.0f}".replace(",", ".")


class Consola:
    def __init__(self, sistema):
        self.s = sistema

    # ================================================================ utilidades
    def leer(self, mensaje):
        try:
            return input(mensaje)
        except EOFError:
            raise Salir()

    def titulo(self, texto):
        print("\n" + "=" * ANCHO)
        print(f" {texto}")
        reloj = "simulado" if self.s.reloj.es_simulado else "real"
        print(f" Reloj del sistema: {mostrar_momento(self.s.ahora())} ({reloj})")
        print("=" * ANCHO)

    def opcion(self, opciones):
        while True:
            valor = self.leer("\n> Opción: ").strip().upper()
            if valor in opciones:
                return valor
            print(f"  Opción no válida. Elija entre: {', '.join(opciones)}")

    def pedir_texto(self, mensaje, defecto=None):
        sufijo = f" [{defecto}]" if defecto else ""
        while True:
            valor = self.leer(f"  {mensaje}{sufijo}: ").strip()
            if valor:
                return valor
            if defecto is not None:
                return defecto
            print("  Este dato es obligatorio.")

    def pedir_fecha(self, mensaje, defecto=None):
        while True:
            texto = self.pedir_texto(mensaje + " (DD-MM-AAAA, hoy, mañana)",
                                     defecto.strftime("%d-%m-%Y") if defecto else None)
            try:
                return leer_fecha(texto, self.s.hoy())
            except ValueError as e:
                print(f"  {e}")

    def pedir_hora(self, mensaje, defecto=None):
        while True:
            texto = self.pedir_texto(mensaje + " (HH:MM)", defecto)
            if texto.lower() == "ahora":
                return bloque_de(self.s.ahora())
            try:
                return hora_a_bloque(texto)
            except ValueError as e:
                print(f"  {e}")

    def pedir_entero(self, mensaje, defecto=None):
        while True:
            texto = self.pedir_texto(mensaje, str(defecto) if defecto is not None else None)
            if texto.isdigit():
                return int(texto)
            print("  Ingrese un número entero.")

    def confirmar(self, mensaje):
        return self.leer(f"  {mensaje} (s/n): ").strip().lower() in ("s", "si", "sí")

    def pausa(self):
        self.leer("\n  [Enter para continuar]")

    def ejecutar_accion(self, accion, *datos):
        """Ejecuta una opción del menú. Si el sistema rechaza la operación por
        una regla de negocio, muestra el motivo en vez de cerrar el programa."""
        try:
            accion(*datos)
        except ErrorNegocio as e:
            print(f"\n  [RECHAZADO] {e}")
            print(f"  Regla aplicada: {e.codigo}")
        except ValueError as e:
            print(f"\n  [DATO INVÁLIDO] {e}")
        self.pausa()

    @staticmethod
    def tabla(columnas, filas):
        if not filas:
            print("  (sin registros)")
            return
        filas = [[str(c) for c in fila] for fila in filas]
        anchos = []                         # ancho de cada columna = su texto más largo
        for i in range(len(columnas)):
            ancho = len(columnas[i])
            for fila in filas:
                ancho = max(ancho, len(fila[i]))
            anchos.append(ancho)
        print("  " + "  ".join(c.ljust(a) for c, a in zip(columnas, anchos)))
        print("  " + "  ".join("-" * a for a in anchos))
        for fila in filas:
            print("  " + "  ".join(c.ljust(a) for c, a in zip(fila, anchos)))

    def fila_reserva(self, r):
        segmentos = self.s.pool.segmentos_de(r)
        recorrido = []                       # espacios por los que pasa, sin repetir
        for g in segmentos:
            if g.espacio_id not in recorrido:
                recorrido.append(g.espacio_id)
        espacios = " > ".join(recorrido) if recorrido else "sin asignar"
        if self.s.pool.rangos_sin_asignar(r) and segmentos and r.esta_activa():
            espacios += " (parcial)"
        return [r.id, r.cliente_id, r.patente, r.producto, mostrar_fecha(r.dia()),
                texto_rango(r.inicio, r.fin), r.estado, pesos(r.valor_cobrado), espacios]

    COLUMNAS_RESERVA = ["Reserva", "Cliente", "Patente", "Prod", "Fecha", "Horario", "Estado",
                        "Valor", "Espacio(s)"]

    def mostrar_traslados(self, traslados):
        if not traslados:
            print("  No había vehículos afectados: no fue necesario mover ninguno.")
            return
        print("  Vehículos reubicados por el sistema (prioridad del propietario):")
        for t in traslados:
            destino = ", ".join(f"{e} {texto_rango(a, b)}" for e, a, b in t["plan"])
            print(f"    - {t['reserva'].id} ({t['reserva'].patente}): {t['tipo']} desde "
                  f"{bloque_a_hora(t['desde'])} -> {destino}")
            if t["tipo"] == "TRASLADO_FORZADO":
                print("      El propietario avisó con menos de 15 min: se registra en el indicador IRP.")
            if any(e == config.ESPACIO_RESPALDO for e, _, _ in t["plan"]):
                print("      Sin espacio libre en el pool: se activa el convenio de respaldo.")

    # ---------------------------------------------------------------- grilla
    def grilla(self, filas, leyenda):
        """filas: [(etiqueta, [celda por bloque])]. Una columna por bloque de 30 min."""
        bloques = range(VENTANA_INICIO, VENTANA_FIN)
        cabecera = "".join(f"{b // 2:02d}" if b % 2 == 0 else "  " for b in bloques)
        print("  " + " " * 14 + cabecera)
        for etiqueta, celdas in filas:
            print("  " + etiqueta.ljust(14) + "".join(c.rjust(2) for c in celdas))
        print("\n  Leyenda: . no cedido   - libre   X bloqueado por el propietario   letra = vehículo")
        for linea in leyenda:
            print("    " + linea)

    def celda(self, espacio_id, fecha, b, codigos):
        if self.s.pool.bloqueado(espacio_id, fecha, b):
            return "X"
        ocupante = self.s.pool.ocupante(espacio_id, fecha, b)
        if ocupante:
            return self.letra(ocupante, codigos)
        return "-" if self.s.pool.disponible(espacio_id, fecha, b) else "."

    @staticmethod
    def letra(reserva_id, codigos):
        """Cada reserva se dibuja con una letra; `codigos` recuerda cuál le tocó."""
        if reserva_id not in codigos:
            codigos[reserva_id] = LETRAS[len(codigos) % len(LETRAS)]
        return codigos[reserva_id]

    def leyenda(self, codigos):
        lineas, actual = [], []
        for rid, letra in codigos.items():
            r = self.s.buscar_reserva(rid)
            actual.append(f"{letra}={rid}({r.patente})")
            if len(actual) == 4:
                lineas.append("  ".join(actual))
                actual = []
        if actual:
            lineas.append("  ".join(actual))
        return lineas

    # ================================================================ principal
    def ejecutar(self):
        try:
            while True:
                self.titulo("CUSTODIA CON VALET - Gestión de estacionamientos del edificio")
                print("  1. Propietario")
                print("  2. Cliente")
                print("  3. Administrador / operador")
                print("  4. Reloj del sistema (demostración)")
                print("  0. Salir")
                op = self.opcion(["1", "2", "3", "4", "0"])
                if op == "1":
                    self.menu_propietario()
                elif op == "2":
                    self.menu_cliente()
                elif op == "3":
                    self.menu_admin()
                elif op == "4":
                    self.menu_reloj()
                else:
                    break
        except (Salir, KeyboardInterrupt):
            pass
        print("\n  Datos guardados en CSV. Hasta pronto.")

    # ============================================================ propietario
    def menu_propietario(self):
        self.titulo("PROPIETARIOS")
        ahora = self.s.ahora()
        self.tabla(["Id", "Nombre", "Espacio", "Estado ahora"],
                   [[p.id, p.nombre, p.espacio_id, self.s.pool.estado_espacio(p.espacio_id, ahora)]
                    for p in self.s.repo.propietarios])
        pid = self.pedir_texto("Id del propietario (0 para volver)").upper()
        if pid == "0":
            return
        if self.s.repo.buscar(self.s.repo.propietarios, pid) is None:
            print("  No existe ese propietario.")
            self.pausa()
            return
        while True:
            prop = self.s.repo.buscar(self.s.repo.propietarios, pid)
            self.titulo(f"PROPIETARIO {prop.id} - {prop.nombre} | Espacio {prop.espacio_id}")
            print(f"  Estado actual del espacio: {self.s.pool.estado_espacio(prop.espacio_id, self.s.ahora())}")
            print("\n  1. Ver mi espacio (próximos 7 días)")
            print("  2. Liberar mi espacio en un período          [obligatoria]")
            print("  3. Bloquear / recuperar mi espacio           [obligatoria]")
            print("  4. Definir plantilla semanal recurrente      [propia]")
            print("  5. Horas cedidas y pago del mes")
            print("  0. Volver")
            op = self.opcion(["1", "2", "3", "4", "5", "0"])
            if op == "0":
                return
            elif op == "1":
                self.ejecutar_accion(self.prop_ver, prop)
            elif op == "2":
                self.ejecutar_accion(self.prop_liberar, prop)
            elif op == "3":
                self.ejecutar_accion(self.prop_bloquear, prop)
            elif op == "4":
                self.ejecutar_accion(self.prop_plantilla, prop)
            elif op == "5":
                self.ejecutar_accion(self.prop_resumen, prop)

    def prop_ver(self, prop):
        hoy = self.s.hoy()
        codigos = {}
        filas = []
        for k in range(7):
            dia = hoy + timedelta(days=k)
            filas.append((mostrar_fecha(dia), [self.celda(prop.espacio_id, dia, b, codigos)
                                               for b in range(VENTANA_INICIO, VENTANA_FIN)]))
        print()
        self.grilla(filas, self.leyenda(codigos))
        print("\n  Plantilla semanal vigente:")
        self.tabla(["Día", "Horario", "Vigencia"],
                   [[DIAS_CORTOS[p.dia_semana], texto_rango(p.inicio, p.fin),
                     f"{p.vigente_desde} a {p.vigente_hasta}"]
                    for p in self.s.propietario.plantilla_vigente(prop.id, hoy)])

    def prop_liberar(self, prop):
        print("\n  Ceder el espacio en un período puntual (además de la plantilla).")
        fecha = self.pedir_fecha("Fecha", self.s.hoy())
        inicio = self.pedir_hora("Desde", "ahora" if fecha == self.s.hoy() else "09:00")
        fin = self.pedir_hora("Hasta", "18:00")
        r = self.s.propietario.liberar(prop.id, fecha, inicio, fin)
        print(f"\n  [OK] {r['espacio']} liberado el {mostrar_fecha(fecha)} "
              f"{texto_rango(r['inicio'], r['fin'])}: {r['bloques_nuevos']} bloques nuevos en el pool.")
        print(f"  Recibirá {pesos(r['bloques_nuevos'] / 2 * config.PAGO_PROPIETARIO_HORA)} "
              f"por estas horas, se usen o no.")

    def prop_bloquear(self, prop):
        print("\n  Recuperar el espacio. Escriba 'ahora' como hora de inicio si ya está llegando.")
        print(f"  Avisar con {config.AVISO_REGRESO_MIN} min o más permite mover el vehículo "
              "antes de que usted llegue.")
        fecha = self.pedir_fecha("Fecha", self.s.hoy())
        inicio = self.pedir_hora("Desde", "ahora" if fecha == self.s.hoy() else "09:00")
        fin = self.pedir_hora("Hasta", bloque_a_hora(VENTANA_FIN))
        motivo = self.pedir_texto("Motivo", "Uso del propietario")
        r = self.s.propietario.bloquear(prop.id, fecha, inicio, fin, motivo)
        print(f"\n  [OK] {r['espacio']} bloqueado el {mostrar_fecha(fecha)} "
              f"{texto_rango(r['inicio'], r['fin'])} (aviso: {r['aviso_min']} min).")
        self.mostrar_traslados(r["traslados"])
        if r["alertas"]:
            print(f"  [ALERTA] En {len(r['alertas'])} bloque(s) hay más reservas que espacios: "
                  "el operador deberá usar el convenio de respaldo.")

    def prop_plantilla(self, prop):
        print("\n  La plantilla declara sus ausencias habituales y reemplaza la semana completa")
        print("  en el período indicado (los días no marcados quedan sin ceder).")
        actuales = self.s.propietario.plantilla_vigente(prop.id, self.s.hoy())
        self.tabla(["Día", "Horario", "Vigencia"],
                   [[DIAS_CORTOS[p.dia_semana], texto_rango(p.inicio, p.fin),
                     f"{p.vigente_desde} a {p.vigente_hasta}"] for p in actuales])
        mapa = {"L": 0, "M": 1, "X": 2, "J": 3, "V": 4, "S": 5, "D": 6}
        while True:
            texto = self.pedir_texto("Días (L,M,X,J,V,S,D separados por coma)", "L,M,X,J,V").upper()
            partes = [p.strip() for p in texto.split(",") if p.strip()]
            if partes and all(p in mapa for p in partes):
                dias = [mapa[p] for p in partes]
                break
            print("  Use las letras L, M, X, J, V, S, D.")
        inicio = self.pedir_hora("Sale del edificio a las", "08:30")
        fin = self.pedir_hora("Regresa a las", "18:00")
        manana = self.s.hoy() + timedelta(days=1)
        desde = self.pedir_fecha("Vigente desde", manana)
        hasta = self.pedir_fecha("Vigente hasta", desde + timedelta(days=90))
        horas = len(set(dias)) * max(0, fin - inicio) / 2
        print(f"\n  Cederá {horas:g} h por semana, aprox. "
              f"{pesos(horas * 52 / 12 * config.PAGO_PROPIETARIO_HORA)} al mes.")
        if not self.confirmar("¿Confirmar la nueva plantilla?"):
            print("  Sin cambios.")
            return
        r = self.s.propietario.definir_plantilla(prop.id, dias, inicio, fin, desde, hasta)
        print(f"\n  [OK] Plantilla registrada para {r['espacio']}: {r['horas_semana']:g} h/semana, "
              f"pago estimado {pesos(r['pago_mensual_estimado'])}/mes.")
        self.mostrar_traslados(r["traslados"])
        for f, b, d, a in r["alertas"][:5]:
            print(f"  [ALERTA] {f} {bloque_a_hora(b)}: {a} reservas y {d} espacios.")

    def prop_resumen(self, prop):
        hoy = self.s.hoy()
        r = self.s.propietario.resumen_mes(prop.id, hoy.year, hoy.month)
        print(f"\n  Mes {hoy.month:02d}-{hoy.year} | espacio {r['espacio']}")
        print(f"  Horas cedidas al pool : {r['horas_cedidas']:g} h")
        print(f"  Horas con vehículo    : {r['horas_ocupadas']:g} h")
        print(f"  Pago al propietario   : {pesos(r['pago'])} "
              f"({pesos(config.PAGO_PROPIETARIO_HORA)} por hora cedida, se use o no)")

    # ================================================================ cliente
    def menu_cliente(self):
        self.titulo("CLIENTES")
        self.tabla(["Id", "Nombre", "Patente", "Teléfono"],
                   [[c.id, c.nombre, c.patente, c.telefono] for c in self.s.repo.clientes])
        cid = self.pedir_texto("Id del cliente (N = registrarse, 0 = volver)").upper()
        if cid == "0":
            return
        if cid == "N":
            self.ejecutar_accion(self.cli_registrar)
            return
        if self.s.repo.buscar(self.s.repo.clientes, cid) is None:
            print("  No existe ese cliente.")
            self.pausa()
            return
        while True:
            cli = self.s.repo.buscar(self.s.repo.clientes, cid)
            self.titulo(f"CLIENTE {cli.id} - {cli.nombre} | Patente {cli.patente}")
            print("  1. Cotizar y reservar custodia (cupo del día)   [obligatoria]")
            print("  2. Cancelar una reserva                         [obligatoria]")
            print("  3. Liberar anticipadamente (retirar antes)      [obligatoria]")
            print("  4. Contratar abono mensual 09:00-18:00          [propia]")
            print("  5. Mis reservas")
            print("  0. Volver")
            op = self.opcion(["1", "2", "3", "4", "5", "0"])
            if op == "0":
                return
            elif op == "1":
                self.ejecutar_accion(self.cli_reservar, cli)
            elif op == "2":
                self.ejecutar_accion(self.cli_cancelar, cli)
            elif op == "3":
                self.ejecutar_accion(self.cli_liberar, cli)
            elif op == "4":
                self.ejecutar_accion(self.cli_abono, cli)
            elif op == "5":
                self.ejecutar_accion(self.cli_listar, cli)

    def cli_registrar(self):
        nombre = self.pedir_texto("Nombre")
        telefono = self.pedir_texto("Teléfono", "-")
        patente = self.pedir_texto("Patente")
        cliente = self.s.cliente.registrar(nombre, telefono, patente)
        print(f"\n  [OK] Cliente registrado con id {cliente.id}.")

    def cli_reservar(self, cli):
        print("\n  Usted entrega su vehículo en el acceso y lo retira a la hora acordada.")
        print(f"  Horario de servicio {texto_rango(VENTANA_INICIO, VENTANA_FIN)}; "
              f"se reserva con al menos {config.ANTICIPACION_MIN_DIAS} día de anticipación.")
        fecha = self.pedir_fecha("Fecha", self.s.hoy() + timedelta(days=1))
        inicio = self.pedir_hora("Hora de llegada", "09:00")
        fin = self.pedir_hora("Hora de retiro", "18:00")
        cot = self.s.cliente.cotizar(cli.id, fecha, inicio, fin)
        print(f"\n  Cupo disponible el {mostrar_fecha(fecha)} {texto_rango(inicio, fin)}.")
        print(f"    Cargo fijo por sesión (recepción y entrega): {pesos(config.CARGO_FIJO_SESION)}")
        for franja, (bloques, monto) in cot.detalle.items():
            print(f"    Franja {franja:<10} {bloques / 2:>4g} h : {pesos(monto)}")
        print(f"    TOTAL: {pesos(cot.valor)}")
        if not self.confirmar("¿Confirmar la reserva?"):
            print("  Reserva no realizada.")
            return
        r = self.s.cliente.reservar(cli.id, fecha, inicio, fin)
        print(f"\n  [OK] Reserva {r.id} CONFIRMADA. El operador asignará el espacio físico.")

    def elegir_reserva(self, cli, estados):
        candidatas = [r for r in self.s.cliente.reservas_de(cli.id) if r.estado in estados]
        self.tabla(self.COLUMNAS_RESERVA, [self.fila_reserva(r) for r in candidatas[:20]])
        if not candidatas:
            return None
        return self.pedir_texto("Id de la reserva").upper()

    def cli_cancelar(self, cli):
        print(f"\n  Cancelación sin costo hasta {config.CANCELACION_GRATIS_HORAS} h antes; "
              f"después se cobra el {int(config.PENALIZACION_CANCELACION * 100)} %.")
        rid = self.elegir_reserva(cli, (Estado.CONFIRMADA,))
        if rid is None:
            return
        motivo = self.pedir_texto("Motivo", "Cambio de planes")
        r = self.s.cliente.cancelar(cli.id, rid, motivo)
        print(f"\n  [OK] Reserva {rid} CANCELADA con {r['horas_antes']:.1f} h de anticipación: "
              f"{r['regla']}. Cobro: {pesos(r['cobro'])}.")

    def cli_liberar(self, cli):
        print("\n  Retira su vehículo antes de la hora: paga lo usado y el resto vuelve al pool.")
        rid = self.elegir_reserva(cli, (Estado.EN_CURSO,))
        if rid is None:
            return
        r = self.s.cliente.liberar_anticipadamente(cli.id, rid)
        print(f"\n  [OK] Reserva {rid} FINALIZADA. {r['detalle']}. Cobro final: {pesos(r['cobro'])}.")

    def cli_abono(self, cli):
        print("\n  Abono mensual (Producto A): cupo garantizado de 09:00 a 18:00 todos los días")
        print(f"  hábiles del mes, pagado por adelantado con {int(config.DESCUENTO_ABONO * 100)} % "
              f"de descuento. Máximo {config.CUPOS_ABONO_MAX} abonos por mes.")
        siguiente = (self.s.hoy().replace(day=1) + timedelta(days=32)).replace(day=1)
        while True:
            texto = self.pedir_texto("Mes (MM-AAAA)", siguiente.strftime("%m-%Y"))
            try:
                mes = datetime.strptime(texto, "%m-%Y")
                break
            except ValueError:
                print("  Use el formato MM-AAAA.")
        cot = self.s.cliente.cotizar_abono(cli.id, mes.year, mes.month)
        print(f"\n  Hay cupo los {len(cot.dias)} días hábiles de {mes:%m-%Y} "
              f"(abonos ya vendidos ese mes: {cot.cupos_usados}).")
        print(f"    Valor por día: {pesos(cot.valor_dia)}   TOTAL MES: {pesos(cot.valor)}")
        print("    Prepagado: un día no usado no se devuelve.")
        if not self.confirmar("¿Contratar el abono?"):
            print("  Abono no contratado.")
            return
        abono, reservas = self.s.cliente.contratar_abono(cli.id, mes.year, mes.month)
        print(f"\n  [OK] Abono {abono.id} contratado: {len(reservas)} reservas creadas "
              f"({reservas[0].id} a {reservas[-1].id}).")

    def cli_listar(self, cli):
        reservas = self.s.cliente.reservas_de(cli.id)
        print()
        self.tabla(self.COLUMNAS_RESERVA, [self.fila_reserva(r) for r in reservas[-25:]])

    # ========================================================== administrador
    def menu_admin(self):
        while True:
            self.titulo("ADMINISTRADOR / OPERADOR DEL SERVICIO")
            print("  1. Ver ocupación del pool (espacios x bloques)")
            print("  2. Asignar reservas pendientes con el motor     [obligatoria]")
            print("  3. Asignar una reserva a un espacio elegido     [obligatoria]")
            print("  4. Reasignar una reserva (contingencia)         [obligatoria]")
            print("  5. Sesiones en el acceso: recepción, entrega,   [propia]")
            print("     exceso de tiempo y no presentación")
            print("  6. Reservas de una fecha")
            print("  7. Capacidad del pool por bloque: d(t), a(t)")
            print("  8. Solicitudes rechazadas")
            print("  9. Historial de eventos")
            print(" 10. Distribución del ingreso del mes")
            print("  0. Volver")
            op = self.opcion([str(i) for i in range(11)])
            if op == "0":
                return
            elif op == "1":
                self.ejecutar_accion(self.adm_ocupacion)
            elif op == "2":
                self.ejecutar_accion(self.adm_asignar_motor)
            elif op == "3":
                self.ejecutar_accion(self.adm_asignar_manual)
            elif op == "4":
                self.ejecutar_accion(self.adm_reasignar)
            elif op == "5":
                self.ejecutar_accion(self.adm_sesiones)
            elif op == "6":
                self.ejecutar_accion(self.adm_reservas)
            elif op == "7":
                self.ejecutar_accion(self.adm_capacidad)
            elif op == "8":
                self.ejecutar_accion(self.adm_rechazos)
            elif op == "9":
                self.ejecutar_accion(self.adm_eventos)
            elif op == "10":
                self.ejecutar_accion(self.adm_distribucion)

    def adm_ocupacion(self):
        fecha = self.pedir_fecha("Fecha", self.s.hoy())
        codigos = {}
        filas = []
        for e in self.s.pool.ids_espacios():
            prop = self.s.pool.espacio(e).propietario_id
            filas.append((f"{e} {prop}", [self.celda(e, fecha, b, codigos)
                                          for b in range(VENTANA_INICIO, VENTANA_FIN)]))
        respaldo = [g for g in self.s.pool.segmentos_dia(fecha.isoformat())
                    if g.espacio_id == config.ESPACIO_RESPALDO]
        if respaldo:
            celdas = []
            for b in range(VENTANA_INICIO, VENTANA_FIN):
                celda = " "
                for g in respaldo:
                    if g.inicio <= b < g.fin:
                        celda = self.letra(g.reserva_id, codigos)
                celdas.append(celda)
            filas.append(("RESPALDO", celdas))
        filas.append(("a(t) reservas", [numero_corto(self.s.pool.demanda(fecha, b))
                                        for b in range(VENTANA_INICIO, VENTANA_FIN)]))
        filas.append(("margen d-a", [numero_corto(self.s.pool.capacidad(fecha, b) - self.s.pool.demanda(fecha, b))
                                     for b in range(VENTANA_INICIO, VENTANA_FIN)]))
        print(f"\n  Pool del {mostrar_fecha(fecha)}")
        self.grilla(filas, self.leyenda(codigos))
        print("    margen = espacios libres d(t) menos reservas a(t); + = 10 o más, ! = desborde."
              " Detalle en la opción 7.")
        pendientes = self.s.admin.pendientes(fecha) if fecha >= self.s.hoy() else []
        if pendientes:
            print(f"\n  {len(pendientes)} reserva(s) de ese día sin espacio asignado: "
                  f"{', '.join(r.id for r, _ in pendientes)}")

    def adm_asignar_motor(self):
        pendientes = self.s.admin.pendientes()
        limite = (self.s.hoy() + timedelta(days=7)).isoformat()
        proximas = [(r, rangos) for r, rangos in pendientes if r.fecha <= limite]
        print("\n  Reservas de los próximos 7 días con períodos sin espacio físico:")
        self.tabla(self.COLUMNAS_RESERVA + ["Pendiente"],
                   [self.fila_reserva(r) + [", ".join(texto_rango(a, b) for a, b in rangos)]
                    for r, rangos in proximas])
        if len(pendientes) > len(proximas):
            print(f"  ... y {len(pendientes) - len(proximas)} reservas posteriores "
                  "(se asignan el día anterior o al recibir el vehículo).")
        if not pendientes:
            return
        print("\n  El motor coloca cada vehículo en el espacio con la racha segura más larga")
        print(f"  (supervivencia s_i(t) >= {config.THETA}); si la supervivencia cae, planifica un traslado.")
        texto = self.pedir_texto("Id de reserva, o una fecha para asignar todas las de ese día")
        try:
            fecha = leer_fecha(texto, self.s.hoy())
        except ValueError:
            fecha = None
        if fecha is not None:
            resultados = self.s.admin.asignar_pendientes(fecha)
            print(f"\n  [OK] {len(resultados)} reserva(s) asignadas el {mostrar_fecha(fecha)}:")
            for reserva, segmentos in resultados:
                print(f"    {reserva.id}: " + ", ".join(f"{g.espacio_id} {texto_rango(g.inicio, g.fin)}"
                                                      for g in segmentos))
            return
        reserva, plan = self.s.admin.proponer(texto.upper())
        print(f"\n  Plan propuesto para {reserva.id}:")
        for e, a, b in plan:
            print(f"    {e:<9} {texto_rango(a, b)}  s_i promedio = "
                  f"{self.s.supervivencia.promedio(e, a, b):.2f}")
        if self.confirmar("¿Aplicar el plan?"):
            _, segmentos = self.s.admin.asignar_automatico(reserva.id)
            print(f"  [OK] {len(segmentos)} segmento(s) asignados.")

    def adm_asignar_manual(self):
        pendientes = [r for r, _ in self.s.admin.pendientes() if not self.s.pool.segmentos_de(r)]
        self.tabla(self.COLUMNAS_RESERVA, [self.fila_reserva(r) for r in pendientes])
        if not pendientes:
            return
        rid = self.pedir_texto("Id de la reserva").upper()
        candidatos = self.s.admin.candidatos(rid)
        print("\n  Espacios libres durante todo el período (más estables primero):")
        self.tabla(["Espacio", "Supervivencia media"], [[e, f"{p:.2f}"] for e, p in candidatos])
        espacio = self.pedir_texto("Espacio a asignar")
        self.s.admin.asignar_manual(rid, espacio)
        print(f"\n  [OK] Reserva {rid} asignada a {espacio.upper()}.")

    def adm_reasignar(self):
        hoy_iso = self.s.hoy().isoformat()
        activas = [r for r in self.s.repo.reservas if r.esta_activa() and r.fecha >= hoy_iso
                   and self.s.pool.segmentos_de(r)]
        activas.sort(key=lambda r: (r.fecha, r.inicio))
        self.tabla(self.COLUMNAS_RESERVA, [self.fila_reserva(r) for r in activas[:25]])
        if not activas:
            return
        rid = self.pedir_texto("Id de la reserva a reasignar").upper()
        reserva = self.s.buscar_reserva(rid)
        print("  Asignación actual:")
        for g in self.s.pool.segmentos_de(reserva):
            print(f"    {g.espacio_id:<9} {texto_rango(g.inicio, g.fin)}  ({g.motivo})")
        minimo = reserva.inicio
        if reserva.dia() == self.s.hoy():
            minimo = max(reserva.inicio, bloque_de(self.s.ahora()))
        desde = self.pedir_hora("Mover desde", bloque_a_hora(minimo))
        hasta = self.pedir_hora("Hasta", bloque_a_hora(reserva.fin))
        candidatos = self.s.admin.candidatos(rid, desde, hasta)
        print("  Espacios compatibles en ese tramo:")
        self.tabla(["Espacio", "Supervivencia media"], [[e, f"{p:.2f}"] for e, p in candidatos])
        espacio = self.pedir_texto("Nuevo espacio")
        motivo = self.pedir_texto("Motivo de la contingencia", "Contingencia operativa")
        r = self.s.admin.reasignar(rid, espacio, desde, hasta, motivo)
        print(f"\n  [OK] {rid}: {'/'.join(r['origen'])} -> {r['destino']} "
              f"{texto_rango(r['desde'], r['hasta'])}.")

    def adm_sesiones(self):
        hoy = self.s.hoy()
        delhoy = [r for r in self.s.pool.reservas_dia(hoy.isoformat()) if r.esta_activa()]
        delhoy.sort(key=lambda r: r.inicio)
        print(f"\n  Reservas activas de hoy ({mostrar_fecha(hoy)}):")
        self.tabla(self.COLUMNAS_RESERVA, [self.fila_reserva(r) for r in delhoy])
        print("\n  1. Registrar recepción del vehículo (llegada)")
        print("  2. Registrar entrega del vehículo (retiro; cobra exceso con 50 % de recargo)")
        print(f"  3. Registrar no presentación (tolerancia {config.TOLERANCIA_NO_PRESENTACION_MIN} min, "
              f"cobro {int(config.COBRO_NO_PRESENTACION * 100)} %)")
        print("  0. Volver")
        op = self.opcion(["1", "2", "3", "0"])
        if op == "0":
            return
        rid = self.pedir_texto("Id de la reserva").upper()
        if op == "1":
            reserva, espacio = self.s.admin.registrar_recepcion(rid)
            print(f"\n  [OK] {reserva.id} EN CURSO. Valet: estacionar {reserva.patente} en {espacio}.")
        elif op == "2":
            r = self.s.admin.registrar_entrega(rid)
            print(f"\n  [OK] {rid} FINALIZADA ({r['motivo']}). {r['detalle']}. "
                  f"Cobro final: {pesos(r['cobro'])}.")
        else:
            r = self.s.admin.registrar_no_presentacion(rid)
            print(f"\n  [OK] {rid} NO PRESENTADA: {r['regla']}. Cobro: {pesos(r['cobro'])}. "
                  "El cupo vuelve al pool.")

    def adm_reservas(self):
        fecha = self.pedir_fecha("Fecha", self.s.hoy())
        reservas = self.s.pool.reservas_dia(fecha.isoformat())
        reservas.sort(key=lambda r: r.inicio)
        print()
        self.tabla(self.COLUMNAS_RESERVA, [self.fila_reserva(r) for r in reservas])
        rid = self.leer("\n  Id para ver el detalle de segmentos (Enter para omitir): ").strip().upper()
        if rid:
            reserva = self.s.buscar_reserva(rid)
            self.tabla(["Segmento", "Espacio", "Horario", "Motivo", "Vigente"],
                       [[g.id, g.espacio_id, texto_rango(g.inicio, g.fin), g.motivo,
                         "sí" if g.vigente else "no"]
                        for g in self.s.repo.asignaciones if g.reserva_id == reserva.id])

    def adm_capacidad(self):
        fecha = self.pedir_fecha("Fecha", self.s.hoy())
        filas = self.s.admin.capacidad_dia(fecha, VENTANA_INICIO, VENTANA_FIN)
        print(f"\n  Lema de factibilidad: el pool cumple si a(t) <= d(t). Se vende hasta d(t) - {config.BETA}.")
        self.tabla(["Bloque", "d(t) libres", "a(t) reservas", "Margen", "Estado"],
                   [[bloque_a_hora(b), d, a, m,
                     "DESBORDE" if m < 0 else ("en colchón" if m < config.BETA else "ok")]
                    for b, d, a, m in filas])

    def adm_rechazos(self):
        filas = self.s.repo.solicitudes_rechazadas[-25:]
        self.tabla(["Id", "Solicitada", "Cliente", "Prod", "Para", "Horario", "Motivo"],
                   [[x.id, x.fecha_hora, x.cliente_id, x.producto, x.fecha_servicio,
                     f"{x.hora_inicio}-{x.hora_fin}", x.motivo] for x in filas])
        print(f"\n  Total de solicitudes no atendidas: {len(self.s.repo.solicitudes_rechazadas)}")

    def adm_distribucion(self):
        hoy = self.s.hoy()
        while True:
            texto = self.pedir_texto("Mes (MM-AAAA)", hoy.strftime("%m-%Y"))
            try:
                mes = datetime.strptime(texto, "%m-%Y")
                break
            except ValueError:
                print("  Use el formato MM-AAAA.")
        r = self.s.admin.distribucion_mes(mes.year, mes.month)
        print(f"\n  Distribución del ingreso, mes {mes.month:02d}-{mes.year}")
        if (mes.year, mes.month) == (hoy.year, hoy.month):
            print("  (mes en curso: ingreso registrado hasta hoy; propietarios y costos del mes completo)")
        self.tabla(["Concepto", "Monto"], [
            ["Ingreso por reservas y abonos", pesos(r["ingreso"])],
            ["- Propietarios ($1.000 por hora cedida)", pesos(r["propietarios"])],
            ["- Comunidad (canon fijo)", pesos(r["canon"])],
            ["- Nómina de valet y seguro", pesos(r["costos"])],
            ["= Margen del operador", pesos(r["margen"])]])

    def adm_eventos(self):
        n = self.pedir_entero("¿Cuántos eventos recientes mostrar?", 20)
        filas = self.s.repo.eventos[-n:]
        self.tabla(["Momento", "Tipo", "Motivo", "Reserva", "Espacio", "Valor", "Detalle"],
                   [[e.fecha_hora, e.tipo, e.motivo[:22], e.reserva_id, e.espacio_id,
                     pesos(e.valor) if e.valor else "", e.detalle[:40]] for e in filas])

    # ================================================================== reloj
    def menu_reloj(self):
        self.titulo("RELOJ DEL SISTEMA")
        print("  Para la demostración el reloj puede fijarse o adelantarse; queda guardado.")
        print("  1. Avanzar minutos")
        print("  2. Fijar fecha y hora")
        print("  3. Usar el reloj real del computador")
        print("  0. Volver")
        op = self.opcion(["1", "2", "3", "0"])
        if op == "1":
            self.s.reloj.avanzar(self.pedir_entero("Minutos a avanzar", 30))
        elif op == "2":
            while True:
                texto = self.pedir_texto("Fecha y hora (AAAA-MM-DD HH:MM)",
                                         self.s.ahora().strftime("%Y-%m-%d %H:%M"))
                try:
                    self.s.reloj.fijar(leer_momento(texto))
                    break
                except ValueError:
                    print("  Formato inválido.")
        elif op == "3":
            self.s.reloj.usar_reloj_real()
        if op != "0":
            print(f"  Reloj: {mostrar_momento(self.s.ahora())}")
            self.pausa()
