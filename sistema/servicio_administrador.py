"""Funcionalidades del administrador (operador del servicio).

Obligatoria: asignar reservas a estacionamientos y reasignarlas ante una
             contingencia, verificando que no haya conflictos.
Propia:      gestionar las sesiones en el acceso: recepción del vehículo,
             entrega con cobro de exceso y registro de no presentación.
"""
from datetime import timedelta

from . import config
from .errores import ErrorNegocio
from .modelo import Estado
from .tiempo import bloque_a_hora, bloque_de, inicio_bloque, momento_iso, texto_rango


class ServicioAdministrador:
    def __init__(self, sistema):
        self.s = sistema

    def _reserva_activa(self, reserva_id):
        reserva = self.s.buscar_reserva(reserva_id)
        if not reserva.esta_activa():
            raise ErrorNegocio(f"La reserva {reserva.id} está {reserva.estado}.", "ESTADO")
        if reserva.dia() < self.s.hoy():
            raise ErrorNegocio("La reserva corresponde a un día pasado.", "FECHA_PASADA")
        return reserva

    def _desde_minimo(self, reserva):
        """No se asigna ni se mueve nada en el pasado: si la reserva es de hoy,
        se parte desde el bloque en curso."""
        if reserva.dia() == self.s.hoy():
            return max(reserva.inicio, bloque_de(self.s.ahora()))
        return reserva.inicio

    # ======================================================= obligatoria: asignar
    def pendientes(self, fecha=None):
        """Reservas activas (de hoy en adelante) con períodos sin espacio físico.
        Devuelve [(reserva, rangos_sin_asignar), ...]."""
        hoy_iso = self.s.hoy().isoformat()
        resultado = []
        for r in self.s.repo.reservas:
            if not r.esta_activa() or r.fecha < hoy_iso:
                continue
            if fecha is not None and r.fecha != fecha.isoformat():
                continue
            rangos = self.s.pool.rangos_sin_asignar(r)
            if rangos:
                resultado.append((r, rangos))
        resultado.sort(key=lambda par: (par[0].fecha, par[0].inicio))
        return resultado

    def proponer(self, reserva_id):
        """Plan del motor para lo que falta asignar, sin aplicarlo."""
        reserva = self._reserva_activa(reserva_id)
        desde_minimo = self._desde_minimo(reserva)
        plan = []
        for inicio, fin in self.s.pool.rangos_sin_asignar(reserva):
            inicio = max(inicio, desde_minimo)
            if inicio < fin:
                plan += self.s.motor.planificar(reserva.dia(), inicio, fin, reserva.id)
        return reserva, plan

    def asignar_automatico(self, reserva_id, guardar=True):
        """Asigna con el motor de colocación todo lo que falta de la reserva."""
        reserva = self._reserva_activa(reserva_id)
        rangos = self.s.pool.rangos_sin_asignar(reserva)
        if not rangos:
            raise ErrorNegocio(f"La reserva {reserva.id} ya tiene espacio en todo su período.",
                               "SIN_CAMBIOS")
        desde_minimo = self._desde_minimo(reserva)
        creados = []
        for inicio, fin in rangos:
            inicio = max(inicio, desde_minimo)
            if inicio < fin:
                plan = self.s.motor.planificar(reserva.dia(), inicio, fin, reserva.id)
                creados += self.s.aplicar_plan(reserva, plan, "COLOCACION")
        if guardar:
            self.s.guardar()
        return reserva, creados

    def asignar_pendientes(self, fecha):
        """Asigna todas las reservas pendientes de un día. Las más largas se
        colocan primero, así toman los espacios más estables (best-fit)."""
        pendientes = self.pendientes(fecha)
        pendientes.sort(key=lambda par: par[0].fin - par[0].inicio, reverse=True)
        resultados = []
        for reserva, _ in pendientes:
            resultados.append(self.asignar_automatico(reserva.id, guardar=False))
        self.s.guardar()
        return resultados

    def candidatos(self, reserva_id, desde=None, hasta=None):
        """Espacios libres en todo el tramo, sin contar el espacio donde ya está."""
        reserva = self._reserva_activa(reserva_id)
        if desde is None:
            desde = reserva.inicio
        desde = max(desde, self._desde_minimo(reserva))
        if hasta is None:
            hasta = reserva.fin
        resultado = []
        for espacio_id, supervivencia in self.s.motor.candidatos_completos(
                reserva.dia(), desde, hasta, reserva.id):
            if not self._ya_esta_en(reserva, espacio_id, desde, hasta):
                resultado.append((espacio_id, supervivencia))
        return resultado

    def _ya_esta_en(self, reserva, espacio_id, desde, hasta):
        for b in range(desde, hasta):
            if self.s.pool.espacio_en(reserva, b) != espacio_id:
                return False
        return True

    def _verificar_espacio(self, reserva, espacio_id, desde, hasta):
        """Antes de mover un vehículo comprueba RN03 (espacio liberado y no
        bloqueado) y RN02 (sin otro vehículo en el mismo bloque)."""
        espacio = self.s.pool.espacio(espacio_id)
        if espacio is None or not espacio.activo:
            raise ErrorNegocio(f"El espacio {espacio_id} no existe o no está activo.", "NO_EXISTE")
        no_disponibles = [b for b in range(desde, hasta)
                          if not self.s.pool.disponible(espacio_id, reserva.dia(), b)]
        if no_disponibles:
            raise ErrorNegocio(
                f"{espacio_id} no está liberado por su propietario en "
                f"{bloque_a_hora(no_disponibles[0])}-{bloque_a_hora(no_disponibles[-1] + 1)} "
                f"(RN03: solo se usa un espacio liberado y no bloqueado).", "NO_DISPONIBLE")
        for b in range(desde, hasta):
            otra = self.s.pool.ocupante(espacio_id, reserva.dia(), b, ignorar=reserva.id)
            if otra:
                raise ErrorNegocio(
                    f"{espacio_id} ya está asignado a la reserva {otra} a las {bloque_a_hora(b)} "
                    f"(RN02: no superposición).", "SUPERPOSICION")

    def asignar_manual(self, reserva_id, espacio_id):
        """Asocia una reserva sin asignación a un espacio elegido, para todo su período."""
        reserva = self._reserva_activa(reserva_id)
        if self.s.pool.segmentos_de(reserva):
            raise ErrorNegocio("La reserva ya tiene espacio asignado; use la opción reasignar.",
                               "ESTADO")
        desde = self._desde_minimo(reserva)
        espacio_id = espacio_id.strip().upper()
        self._verificar_espacio(reserva, espacio_id, desde, reserva.fin)
        self.s.crear_segmento(reserva, espacio_id, desde, reserva.fin, "ASIGNACION_MANUAL")
        self.s.registrar_evento("ASIGNACION", reserva, espacio_id=espacio_id, inicio=desde,
                                motivo="ASIGNACION_MANUAL",
                                detalle=f"- -> {espacio_id} ({texto_rango(desde, reserva.fin)})")
        self.s.guardar()
        return reserva

    # ===================================================== obligatoria: reasignar
    def reasignar(self, reserva_id, espacio_id, desde=None, hasta=None, motivo=""):
        """Mueve una reserva (o un tramo de ella) a otro espacio compatible."""
        reserva = self._reserva_activa(reserva_id)
        desde_minimo = self._desde_minimo(reserva)
        if desde is None:
            desde = reserva.inicio
        desde = max(desde, desde_minimo)
        if hasta is None:
            hasta = reserva.fin
        if not (reserva.inicio <= desde < hasta <= reserva.fin):
            raise ErrorNegocio(f"El tramo debe estar dentro de la reserva "
                               f"({texto_rango(desde_minimo, reserva.fin)}).", "PERIODO_INVALIDO")
        espacio_id = espacio_id.strip().upper()
        if self._ya_esta_en(reserva, espacio_id, desde, hasta):
            raise ErrorNegocio(f"La reserva ya está en {espacio_id} en ese tramo.", "SIN_CAMBIOS")
        self._verificar_espacio(reserva, espacio_id, desde, hasta)

        origen = []
        for espacio_anterior, _, _ in self.s.recortar(reserva, desde, hasta):
            if espacio_anterior not in origen:
                origen.append(espacio_anterior)
        if not origen:
            origen = ["sin asignar"]
        self.s.crear_segmento(reserva, espacio_id, desde, hasta, "REASIGNACION_MANUAL")
        self.s.registrar_evento("REASIGNACION", reserva, espacio_id=espacio_id, inicio=desde,
                                fin=hasta, motivo=motivo or "Contingencia",
                                detalle=f"{'/'.join(origen)} -> {espacio_id} "
                                        f"({texto_rango(desde, hasta)})")
        self.s.guardar()
        return {"reserva": reserva, "origen": origen, "destino": espacio_id,
                "desde": desde, "hasta": hasta}

    # ========================================== propia: sesiones en el acceso
    def registrar_recepcion(self, reserva_id):
        """El valet recibe vehículo y llaves (CONFIRMADA -> EN_CURSO). Si la
        reserva aún no tiene espacio, el motor lo asigna en ese momento."""
        reserva = self.s.buscar_reserva(reserva_id)
        if reserva.estado != Estado.CONFIRMADA:
            raise ErrorNegocio(f"La reserva está {reserva.estado}; solo se recibe una reserva "
                               "CONFIRMADA.", "ESTADO")
        ahora = self.s.ahora()
        if reserva.dia() != ahora.date():
            raise ErrorNegocio("La recepción se registra el mismo día del servicio.", "FECHA")
        limite = self.s.limite_recepcion(reserva)
        if ahora < limite:
            raise ErrorNegocio(f"Demasiado temprano: la recepción abre "
                               f"{config.RECEPCION_ANTICIPADA_MIN} min antes del inicio "
                               f"({limite.strftime('%H:%M')}).", "PLAZO")
        if ahora >= inicio_bloque(reserva.dia(), reserva.fin):
            raise ErrorNegocio("El período de la reserva ya terminó.", "PLAZO")

        if self.s.pool.rangos_sin_asignar(reserva):
            self.asignar_automatico(reserva.id, guardar=False)
        reserva.cambiar_estado(Estado.EN_CURSO, ahora)
        reserva.recepcion_en = momento_iso(ahora)
        bloque = max(reserva.inicio, bloque_de(ahora))
        espacio = self.s.pool.espacio_en(reserva, bloque) or ""
        self.s.registrar_evento("RECEPCION", reserva, espacio_id=espacio, motivo="VALET",
                                detalle=f"Vehículo {reserva.patente} y llaves recibidos")
        self.s.guardar()
        return reserva, espacio

    def registrar_entrega(self, reserva_id):
        """El valet entrega el vehículo (EN_CURSO -> FINALIZADA), con cobro de
        exceso si corresponde."""
        reserva = self.s.buscar_reserva(reserva_id)
        resultado = self.s.finalizar_custodia(reserva, self.s.ahora())
        self.s.guardar()
        return resultado

    def registrar_no_presentacion(self, reserva_id):
        """El cliente no llegó: se cobra el 50 % y el cupo vuelve al pool."""
        reserva = self.s.buscar_reserva(reserva_id)
        if reserva.estado != Estado.CONFIRMADA:
            raise ErrorNegocio(f"La reserva está {reserva.estado}; solo una reserva CONFIRMADA "
                               "puede marcarse como no presentada.", "ESTADO")
        ahora = self.s.ahora()
        limite = inicio_bloque(reserva.dia(), reserva.inicio) + timedelta(
            minutes=config.TOLERANCIA_NO_PRESENTACION_MIN)
        if ahora < limite:
            raise ErrorNegocio(f"Aún corre la tolerancia de {config.TOLERANCIA_NO_PRESENTACION_MIN} "
                               f"min (hasta {limite.strftime('%d-%m %H:%M')}).", "PLAZO")
        if reserva.producto == "A":
            cobro = reserva.valor_reserva
            regla = "día de abono prepagado"
        else:
            cobro = round(reserva.valor_reserva * config.COBRO_NO_PRESENTACION)
            regla = f"{int(config.COBRO_NO_PRESENTACION * 100)} % del valor"
        liberados = self.s.recortar(reserva, reserva.inicio, reserva.fin)
        reserva.cambiar_estado(Estado.NO_PRESENTADA, ahora)
        reserva.valor_cobrado = cobro
        reserva.motivo_cierre = "No presentación"
        self.s.registrar_evento("NO_PRESENTACION", reserva, valor=cobro, motivo="NO_SHOW",
                                detalle=f"{regla}; {len(liberados)} tramo(s) devueltos al pool")
        self.s.guardar()
        return {"reserva": reserva, "cobro": cobro, "regla": regla}

    # ============================================== distribución del ingreso
    def distribucion_mes(self, anio, mes):
        """Reparto del ingreso del mes (Entrega 1, sección 2): el operador paga
        a los propietarios ($1.000 por hora cedida), el canon y sus costos, y
        retiene el residuo. El ingreso es el valor de las reservas del mes
        (las confirmadas cuentan a su valor acordado)."""
        prefijo = f"{anio:04d}-{mes:02d}"
        ingreso = 0
        for r in self.s.repo.reservas:
            if r.fecha.startswith(prefijo):
                ingreso += r.valor_cobrado
        propietarios = 0
        for p in self.s.repo.propietarios:
            propietarios += self.s.propietario.resumen_mes(p.id, anio, mes)["pago"]
        costos = config.NOMINA_VALET_MES + config.SEGURO_Y_OTROS_MES
        margen = ingreso - propietarios - config.CANON_COMUNIDAD_MES - costos
        return {"ingreso": ingreso, "propietarios": propietarios,
                "canon": config.CANON_COMUNIDAD_MES, "costos": costos, "margen": margen}

    # ================================================================ consultas
    def capacidad_dia(self, fecha, inicio, fin):
        """[(bloque, d, a, margen), ...] para revisar el lema de factibilidad."""
        filas = []
        for b in range(inicio, fin):
            d = self.s.pool.capacidad(fecha, b)
            a = self.s.pool.demanda(fecha, b)
            filas.append((b, d, a, d - a))
        return filas
