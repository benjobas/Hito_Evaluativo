"""Funcionalidades del cliente.

Obligatoria: reservar custodia (Producto B) y cancelarla o liberarla antes.
Propia:      contratar un abono mensual de cupo comprometido (Producto A).
"""
from dataclasses import dataclass
from datetime import date, timedelta

from . import config
from .errores import ErrorNegocio
from .modelo import Abono, Cliente, Estado, Reserva
from .tiempo import (ABONO_FIN, ABONO_INICIO, VENTANA_FIN, VENTANA_INICIO, bloque_a_hora,
                     dias_habiles_del_mes, inicio_bloque, momento_iso, mostrar_fecha, texto_rango)


@dataclass
class Cotizacion:
    """Respuesta a una solicitud aceptable de Producto B, antes de confirmarla."""
    cliente_id: str
    fecha: date
    inicio: int
    fin: int
    valor: int
    detalle: dict            # franja -> (bloques, monto)


@dataclass
class CotizacionAbono:
    cliente_id: str
    anio: int
    mes: int
    dias: list               # fechas hábiles del mes
    valor_dia: int
    valor: int
    cupos_usados: int


class ServicioCliente:
    def __init__(self, sistema):
        self.s = sistema

    # ================================================================ registro
    def registrar(self, nombre, telefono, patente):
        nombre = nombre.strip()
        patente = patente.strip().upper()
        if not nombre or not patente:
            raise ErrorNegocio("El nombre y la patente son obligatorios.", "DATOS")
        for c in self.s.repo.clientes:
            if c.patente == patente:
                raise ErrorNegocio(f"La patente {patente} ya está registrada.", "DUPLICADO")
        cliente = Cliente(id=self.s.repo.nuevo_id(self.s.repo.clientes, "C", 2), nombre=nombre,
                          telefono=telefono.strip(), patente=patente)
        self.s.repo.clientes.append(cliente)
        self.s.guardar()
        return cliente

    def reservas_de(self, cliente_id):
        reservas = [r for r in self.s.repo.reservas if r.cliente_id == cliente_id]
        reservas.sort(key=lambda r: (r.fecha, r.inicio))
        return reservas

    def _reserva_propia(self, cliente_id, reserva_id):
        reserva = self.s.buscar_reserva(reserva_id)
        if reserva.cliente_id != cliente_id:
            raise ErrorNegocio(f"La reserva {reserva.id} no pertenece al cliente {cliente_id}.",
                               "PERMISO")
        return reserva

    def _reserva_superpuesta(self, cliente_id, fecha_iso, inicio, fin):
        """Un cliente tiene un vehículo: no puede tener dos custodias a la vez."""
        for r in self.s.pool.reservas_dia(fecha_iso):
            se_cruzan = r.inicio < fin and inicio < r.fin
            if r.cliente_id == cliente_id and r.esta_activa() and se_cruzan:
                return r
        return None

    def _rechazar(self, cliente_id, producto, fecha, inicio, fin, codigo, mensaje):
        """Deja la solicitud no atendida en el historial y avisa al usuario."""
        self.s.registrar_rechazo(cliente_id, producto, fecha.isoformat(), inicio, fin, codigo, mensaje)
        self.s.guardar()
        raise ErrorNegocio(mensaje, codigo)

    # ===================================================== obligatoria: reservar
    def _validar_solicitud(self, cliente, fecha, inicio, fin):
        """Revisa las reglas en orden; la primera que falla rechaza la solicitud."""
        if inicio >= fin:
            raise ErrorNegocio("La hora de retiro debe ser posterior a la de llegada.",
                               "PERIODO_INVALIDO")

        if inicio < VENTANA_INICIO or fin > VENTANA_FIN:
            self._rechazar(cliente.id, "B", fecha, inicio, fin, "FUERA_DE_VENTANA",
                           f"El servicio opera de {texto_rango(VENTANA_INICIO, VENTANA_FIN)}.")

        primera_fecha = self.s.hoy() + timedelta(days=config.ANTICIPACION_MIN_DIAS)
        if fecha < primera_fecha:
            self._rechazar(cliente.id, "B", fecha, inicio, fin, "ANTICIPACION",
                           f"El cupo del día se solicita con al menos {config.ANTICIPACION_MIN_DIAS} "
                           f"día de anticipación: la primera fecha disponible es "
                           f"{mostrar_fecha(primera_fecha)}.")

        otra = self._reserva_superpuesta(cliente.id, fecha.isoformat(), inicio, fin)
        if otra:
            self._rechazar(cliente.id, "B", fecha, inicio, fin, "SUPERPOSICION",
                           f"Ya tiene la reserva {otra.id} ({texto_rango(otra.inicio, otra.fin)}) "
                           f"que se superpone con ese horario.")

        # RN03 + lema de factibilidad: a(t) + 1 <= d(t) - beta en cada bloque
        faltan = self.s.pool.bloques_sin_capacidad(fecha, inicio, fin, config.BETA)
        if faltan:
            ejemplos = []
            for b, d, a in faltan[:4]:
                ejemplos.append(f"{bloque_a_hora(b)} (libres {d}, reservados {a})")
            puntos = "..." if len(faltan) > 4 else ""
            self._rechazar(cliente.id, "B", fecha, inicio, fin, "SIN_CAPACIDAD",
                           f"El pool no puede garantizar el cupo en {len(faltan)} bloque(s), "
                           f"considerando el colchón de {config.BETA} espacios: "
                           f"{', '.join(ejemplos)}{puntos}")

    def cotizar(self, cliente_id, fecha, inicio, fin):
        """Verifica que la solicitud es aceptable y calcula el precio."""
        cliente = self.s.buscar_cliente(cliente_id)
        self._validar_solicitud(cliente, fecha, inicio, fin)
        valor, detalle = self.s.tarifas.cotizar_b(inicio, fin)
        return Cotizacion(cliente.id, fecha, inicio, fin, valor, detalle)

    def reservar(self, cliente_id, fecha, inicio, fin):
        """Crea la reserva CONFIRMADA. El espacio físico lo asigna el operador."""
        cotizacion = self.cotizar(cliente_id, fecha, inicio, fin)
        cliente = self.s.buscar_cliente(cliente_id)
        ahora = momento_iso(self.s.ahora())
        reserva = Reserva(
            id=self.s.repo.nuevo_id(self.s.repo.reservas, "R"), cliente_id=cliente.id,
            patente=cliente.patente, producto="B", fecha=fecha.isoformat(), inicio=inicio,
            fin=fin, estado=Estado.CONFIRMADA, valor_reserva=cotizacion.valor,
            valor_cobrado=cotizacion.valor, abono_id="", creada_en=ahora, actualizada_en=ahora,
            recepcion_en="", entrega_en="", motivo_cierre="")
        self.s.repo.reservas.append(reserva)
        self.s.registrar_evento("CREACION", reserva, valor=reserva.valor_reserva, motivo="PRODUCTO_B",
                                detalle="Cupo garantizado por el pool; espacio físico pendiente")
        self.s.guardar()
        return reserva

    # ===================================================== obligatoria: cancelar
    def cancelar(self, cliente_id, reserva_id, motivo=""):
        """Sin costo hasta 12 h antes; después se cobra el 50 %."""
        reserva = self._reserva_propia(cliente_id, reserva_id)
        if reserva.estado == Estado.EN_CURSO:
            raise ErrorNegocio("El vehículo ya fue recibido: corresponde liberar anticipadamente.",
                               "ESTADO")
        if reserva.estado != Estado.CONFIRMADA:
            raise ErrorNegocio(f"La reserva está {reserva.estado} y no puede cancelarse.", "ESTADO")
        ahora = self.s.ahora()
        comienzo = inicio_bloque(reserva.dia(), reserva.inicio)
        if ahora >= comienzo:
            raise ErrorNegocio("La reserva ya comenzó y no puede cancelarse; si el vehículo no "
                               "llega, el operador registrará la no presentación.", "PLAZO")

        horas_antes = (comienzo - ahora).total_seconds() / 3600
        if reserva.producto == "A":
            cobro = reserva.valor_reserva
            regla = "día de abono prepagado: se libera el cupo sin devolución"
        elif horas_antes >= config.CANCELACION_GRATIS_HORAS:
            cobro = 0
            regla = f"sin costo (aviso de {config.CANCELACION_GRATIS_HORAS} h o más)"
        else:
            cobro = round(reserva.valor_reserva * config.PENALIZACION_CANCELACION)
            regla = (f"se cobra el {int(config.PENALIZACION_CANCELACION * 100)} % "
                     f"(aviso menor a {config.CANCELACION_GRATIS_HORAS} h)")

        reserva.cambiar_estado(Estado.CANCELADA, ahora)
        reserva.valor_cobrado = cobro
        reserva.motivo_cierre = motivo or "Cancelación del cliente"
        liberados = self.s.recortar(reserva, reserva.inicio, reserva.fin)
        self.s.registrar_evento("CANCELACION", reserva, valor=cobro, motivo=reserva.motivo_cierre,
                                detalle=f"{horas_antes:.1f} h de anticipación; {regla}; "
                                        f"{len(liberados)} tramo(s) devueltos al pool")
        self.s.guardar()
        return {"reserva": reserva, "cobro": cobro, "regla": regla, "horas_antes": horas_antes}

    # ===================================================== obligatoria: liberar
    def liberar_anticipadamente(self, cliente_id, reserva_id):
        """El cliente retira su vehículo antes de la hora: se cobra lo usado y
        el resto del período vuelve al pool para otras reservas."""
        reserva = self._reserva_propia(cliente_id, reserva_id)
        if reserva.estado == Estado.CONFIRMADA:
            raise ErrorNegocio("El vehículo aún no ha sido recibido; si no usará la reserva, "
                               "cancélela.", "ESTADO")
        if inicio_bloque(reserva.dia(), reserva.fin) <= self.s.ahora():
            raise ErrorNegocio("El período contratado ya terminó: el operador registra la entrega "
                               "y el eventual exceso.", "PLAZO")
        resultado = self.s.finalizar_custodia(reserva, self.s.ahora())
        self.s.guardar()
        return resultado

    # ======================================== propia: abono mensual (Producto A)
    def cotizar_abono(self, cliente_id, anio, mes):
        """Cupo comprometido 09:00-18:00 todos los días hábiles de un mes.

        Reglas:
          * se contrata para un mes futuro completo y se paga por adelantado
            (15 % de descuento sobre la carta del Producto A);
          * se cobra $22.190 por día hábil ($443.800 en un mes de 20 días, como
            en el informe); un día prepagado que no se usa no se devuelve;
          * cupos limitados a N_A = 16 por mes (piso del pool menos colchón);
          * todo o nada: si un solo día del mes no tiene cupo garantizable
            con el colchón beta, el abono se rechaza.
        """
        cliente = self.s.buscar_cliente(cliente_id)
        if not 1 <= mes <= 12:
            raise ErrorNegocio("Mes inválido.", "PERIODO_INVALIDO")
        primer_dia = date(anio, mes, 1)
        mes_texto = f"{anio:04d}-{mes:02d}"
        dias = dias_habiles_del_mes(anio, mes)
        abonos_del_mes = [a for a in self.s.repo.abonos if a.mes == mes_texto and a.estado == "VIGENTE"]

        def rechazar(codigo, mensaje):
            self._rechazar(cliente.id, "A", primer_dia, ABONO_INICIO, ABONO_FIN, codigo, mensaje)

        if primer_dia <= self.s.hoy():
            rechazar("ANTICIPACION", "El abono se contrata para un mes futuro completo.")
        for a in abonos_del_mes:
            if a.cliente_id == cliente.id:
                rechazar("SUPERPOSICION", f"El cliente ya tiene un abono vigente para {mes_texto}.")
        if len(abonos_del_mes) >= config.CUPOS_ABONO_MAX:
            rechazar("SIN_CUPOS", f"Se alcanzó el máximo de {config.CUPOS_ABONO_MAX} abonos del mes.")

        dias_con_choque = []
        dias_sin_cupo = []
        for dia in dias:
            if self._reserva_superpuesta(cliente.id, dia.isoformat(), ABONO_INICIO, ABONO_FIN):
                dias_con_choque.append(dia)
            if self.s.pool.bloques_sin_capacidad(dia, ABONO_INICIO, ABONO_FIN, config.BETA):
                dias_sin_cupo.append(dia)
        if dias_con_choque:
            lista = ", ".join(mostrar_fecha(d) for d in dias_con_choque[:3])
            rechazar("SUPERPOSICION", f"Tiene reservas que se superponen con la jornada del abono: "
                                      f"{lista}.")
        if dias_sin_cupo:
            lista = ", ".join(mostrar_fecha(d) for d in dias_sin_cupo[:4])
            puntos = "..." if len(dias_sin_cupo) > 4 else ""
            rechazar("SIN_CAPACIDAD", f"{len(dias_sin_cupo)} de {len(dias)} días hábiles no tienen "
                                      f"cupo garantizable 09:00-18:00: {lista}{puntos}")

        valor_dia = self.s.tarifas.valor_dia_abono()
        return CotizacionAbono(cliente.id, anio, mes, dias, valor_dia, valor_dia * len(dias),
                               len(abonos_del_mes))

    def contratar_abono(self, cliente_id, anio, mes):
        """Crea el abono y una reserva de Producto A por cada día hábil del mes."""
        cotizacion = self.cotizar_abono(cliente_id, anio, mes)
        cliente = self.s.buscar_cliente(cliente_id)
        ahora = momento_iso(self.s.ahora())
        abono = Abono(id=self.s.repo.nuevo_id(self.s.repo.abonos, "AB", 3), cliente_id=cliente.id,
                      patente=cliente.patente, mes=f"{anio:04d}-{mes:02d}",
                      dias=len(cotizacion.dias), valor=cotizacion.valor, estado="VIGENTE",
                      creado_en=ahora)
        self.s.repo.abonos.append(abono)

        reservas = []
        for dia in cotizacion.dias:
            reserva = Reserva(
                id=self.s.repo.nuevo_id(self.s.repo.reservas, "R"), cliente_id=cliente.id,
                patente=cliente.patente, producto="A", fecha=dia.isoformat(), inicio=ABONO_INICIO,
                fin=ABONO_FIN, estado=Estado.CONFIRMADA, valor_reserva=cotizacion.valor_dia,
                valor_cobrado=cotizacion.valor_dia, abono_id=abono.id, creada_en=ahora,
                actualizada_en=ahora, recepcion_en="", entrega_en="", motivo_cierre="")
            self.s.repo.reservas.append(reserva)
            self.s.registrar_evento("CREACION", reserva, valor=cotizacion.valor_dia,
                                    motivo="PRODUCTO_A", detalle=f"Día de abono {abono.id}")
            reservas.append(reserva)

        self.s.registrar_evento("ABONO_CONTRATADO", fecha=cotizacion.dias[0].isoformat(),
                                inicio=ABONO_INICIO, fin=ABONO_FIN, valor=cotizacion.valor,
                                motivo="PRODUCTO_A", cliente_id=cliente.id,
                                detalle=f"{abono.id} cliente {cliente.id}: {len(cotizacion.dias)} días")
        self.s.guardar()
        return abono, reservas
