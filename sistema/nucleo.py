"""Núcleo del sistema.

La clase Sistema arma todas las piezas (repositorio, reloj, pool, motor y los
tres servicios) y ofrece las operaciones que comparten los servicios:
  * búsquedas con mensaje de error claro;
  * registro del historial (eventos y solicitudes rechazadas);
  * manejo de segmentos (crear, recortar, aplicar un plan del motor);
  * reacomodo de vehículos cuando un propietario recupera su espacio;
  * cierre de una custodia (entrega a tiempo, anticipada o con exceso).
"""
import math
import os
from datetime import timedelta

from . import config, demo
from .colocacion import MotorColocacion
from .errores import ErrorNegocio
from .indicadores import Indicadores
from .modelo import Estado, Evento, Segmento, SolicitudRechazada
from .pool import Pool
from .repositorio import Repositorio
from .servicio_administrador import ServicioAdministrador
from .servicio_cliente import ServicioCliente
from .servicio_propietario import ServicioPropietario
from .supervivencia import Supervivencia
from .tarifas import Tarifario
from .tiempo import Reloj, bloque_a_hora, bloque_de, inicio_bloque, momento_iso, texto_rango

CARPETA_CODIGO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUTA_SUPERVIVENCIA = os.path.join(CARPETA_CODIGO, "datos_base", "supervivencia.csv")

# Motivo del segmento -> tipo de evento que se registra en el historial
TIPO_EVENTO_SEGMENTO = {
    "COLOCACION": "ASIGNACION",
    "ASIGNACION_MANUAL": "ASIGNACION",
    "EXCESO": "ASIGNACION",
    "REASIGNACION_MANUAL": "REASIGNACION",
    "TRASLADO_PLANIFICADO": "REASIGNACION",
    "TRASLADO_PREVENTIVO": "REASIGNACION",
    "TRASLADO_FORZADO": "REASIGNACION",
    "REPLANIFICACION": "REASIGNACION",
    config.ESPACIO_RESPALDO: "REASIGNACION",
}


class Sistema:
    def __init__(self, carpeta_datos):
        self.carpeta = carpeta_datos
        self.repo = Repositorio(carpeta_datos)
        self.reloj = Reloj(os.path.join(carpeta_datos, "reloj.json"))
        # Modo demo: si hay punto de partida guardado y el reloj no está fijado,
        # se arranca en el momento de la demo y no en la hora real (que puede
        # quedar fuera del período que cubren los datos).
        inicio = demo.momento_inicio(carpeta_datos)
        if inicio is not None and not self.reloj.es_simulado:
            self.reloj.fijar(inicio)
        self.supervivencia = Supervivencia(RUTA_SUPERVIVENCIA)
        self.tarifas = Tarifario()
        self.pool = Pool(self.repo)
        self.motor = MotorColocacion(self.pool, self.supervivencia, config.THETA)
        self.propietario = ServicioPropietario(self)
        self.cliente = ServicioCliente(self)
        self.admin = ServicioAdministrador(self)
        self.indicadores = Indicadores(self)
        self.guardado_automatico = True     # el generador de datos lo desactiva para ir más rápido
        # Aumenta con cada operación guardada: el dashboard lo usa para saber
        # que los datos cambiaron y recalcular sin intervención del usuario.
        self.version = 0

    # =============================================================== básicos
    @property
    def es_demo(self):
        return demo.hay_demo(self.carpeta)

    def reiniciar_demo(self):
        """Vuelve datos y reloj al punto de partida de la demo. El mismo objeto
        Sistema se recarga, así las pantallas que lo usan no quedan apuntando
        a datos viejos; la versión sigue subiendo para invalidar cachés."""
        demo.restaurar(self.carpeta)
        version = self.version
        self.__init__(self.carpeta)
        self.version = version + 1

    def ahora(self):
        return self.reloj.ahora()

    def hoy(self):
        return self.ahora().date()

    def guardar(self):
        self.version += 1
        if self.guardado_automatico:
            self.repo.guardar()

    # ============================================================= búsquedas
    def buscar_reserva(self, reserva_id):
        reserva = self.repo.buscar(self.repo.reservas, reserva_id)
        if reserva is None:
            raise ErrorNegocio(f"No existe la reserva '{reserva_id}'.", "NO_EXISTE")
        return reserva

    def buscar_cliente(self, cliente_id):
        cliente = self.repo.buscar(self.repo.clientes, cliente_id)
        if cliente is None:
            raise ErrorNegocio(f"No existe el cliente '{cliente_id}'.", "NO_EXISTE")
        return cliente

    def buscar_propietario(self, propietario_id):
        propietario = self.repo.buscar(self.repo.propietarios, propietario_id)
        if propietario is None:
            raise ErrorNegocio(f"No existe el propietario '{propietario_id}'.", "NO_EXISTE")
        return propietario

    def propietario_de(self, espacio_id):
        espacio = self.pool.espacio(espacio_id)
        if espacio is None:
            return ""
        return espacio.propietario_id

    # ============================================================= historial
    def registrar_evento(self, tipo, reserva=None, espacio_id="", fecha="", inicio=None,
                         fin=None, valor=0, motivo="", detalle="", cliente_id=""):
        """Agrega una fila a eventos.csv. Si se entrega la reserva, se copian sus
        datos (cliente, producto, fecha, horario y estado)."""
        producto = estado = ""
        if reserva is not None:
            cliente_id = reserva.cliente_id
            producto = reserva.producto
            estado = reserva.estado
            if not fecha:
                fecha = reserva.fecha
            if inicio is None:
                inicio = reserva.inicio
            if fin is None:
                fin = reserva.fin
        evento = Evento(
            id=self.repo.nuevo_id(self.repo.eventos, "EV", 6),
            fecha_hora=momento_iso(self.ahora()),
            tipo=tipo,
            motivo=motivo,
            reserva_id=reserva.id if reserva else "",
            espacio_id=espacio_id,
            propietario_id=self.propietario_de(espacio_id),
            cliente_id=cliente_id,
            producto=producto,
            fecha_servicio=fecha,
            hora_inicio=bloque_a_hora(inicio) if inicio is not None else "",
            hora_fin=bloque_a_hora(fin) if fin is not None else "",
            estado_reserva=estado,
            valor=valor,
            detalle=detalle,
        )
        self.repo.eventos.append(evento)
        return evento

    def registrar_rechazo(self, cliente_id, producto, fecha_iso, inicio, fin, motivo, detalle):
        """Guarda una solicitud no atendida en solicitudes_rechazadas.csv."""
        self.repo.solicitudes_rechazadas.append(SolicitudRechazada(
            id=self.repo.nuevo_id(self.repo.solicitudes_rechazadas, "SR"),
            fecha_hora=momento_iso(self.ahora()),
            cliente_id=cliente_id, producto=producto, fecha_servicio=fecha_iso,
            hora_inicio=bloque_a_hora(inicio), hora_fin=bloque_a_hora(fin),
            motivo=motivo, detalle=detalle))

    # ============================================================= segmentos
    def crear_segmento(self, reserva, espacio_id, inicio, fin, motivo):
        segmento = Segmento(
            id=self.repo.nuevo_id(self.repo.asignaciones, "S", 5), reserva_id=reserva.id,
            espacio_id=espacio_id, fecha=reserva.fecha, inicio=inicio, fin=fin,
            motivo=motivo, vigente=True, creado_en=momento_iso(self.ahora()))
        self.repo.asignaciones.append(segmento)
        return segmento

    def recortar(self, reserva, desde, hasta):
        """Quita a la reserva los bloques [desde, hasta) de sus segmentos y
        devuelve los tramos liberados como [(espacio, inicio, fin), ...].

        Para cada segmento hay cuatro casos (=== segmento, [   ] recorte):

          1) el recorte cae al medio     ====[    ]====   -> quedan dos segmentos
          2) el recorte toca el final    ======[    ]     -> se acorta el fin
          3) el recorte toca el inicio      [    ]======  -> se atrasa el inicio
          4) el recorte lo cubre entero    [ ====== ]     -> el segmento se anula
        """
        quitados = []
        for seg in self.pool.segmentos_de(reserva):
            corte_inicio = max(seg.inicio, desde)
            corte_fin = min(seg.fin, hasta)
            if corte_inicio >= corte_fin:
                continue                                    # este segmento no se toca
            quitados.append((seg.espacio_id, corte_inicio, corte_fin))
            queda_antes = seg.inicio < corte_inicio
            queda_despues = seg.fin > corte_fin
            if queda_antes and queda_despues:               # caso 1
                self.crear_segmento(reserva, seg.espacio_id, corte_fin, seg.fin, seg.motivo)
                seg.fin = corte_inicio
            elif queda_antes:                               # caso 2
                seg.fin = corte_inicio
            elif queda_despues:                             # caso 3
                seg.inicio = corte_fin
            else:                                           # caso 4
                seg.vigente = False
        return quitados

    def aplicar_plan(self, reserva, plan, motivo_inicial, espacio_anterior=""):
        """Crea los segmentos de un plan del motor y deja cada paso en el historial.
        El primer tramo lleva `motivo_inicial`; los siguientes son traslados
        planificados; un tramo en RESPALDO registra además un desborde."""
        creados = []
        anterior = espacio_anterior or "-"
        for numero, (espacio, inicio, fin) in enumerate(plan):
            if espacio == config.ESPACIO_RESPALDO:
                motivo = config.ESPACIO_RESPALDO
            elif numero == 0:
                motivo = motivo_inicial
            else:
                motivo = "TRASLADO_PLANIFICADO"
            creados.append(self.crear_segmento(reserva, espacio, inicio, fin, motivo))
            self.registrar_evento(TIPO_EVENTO_SEGMENTO.get(motivo, "REASIGNACION"), reserva,
                                  espacio_id=espacio, inicio=inicio, fin=fin, motivo=motivo,
                                  detalle=f"{anterior} -> {espacio} ({texto_rango(inicio, fin)})")
            if espacio == config.ESPACIO_RESPALDO:
                self.registrar_evento("DESBORDE", reserva, espacio_id=espacio, inicio=inicio,
                                      fin=fin, motivo="SIN_ESPACIO_EN_POOL",
                                      detalle="Se activa el convenio de respaldo con playa vecina")
            anterior = espacio
        return creados

    # ===================================== prioridad del propietario (RN01)
    def clasificar_traslado(self, reserva, fecha, bloque):
        """Regla de aviso de regreso: con 15 min o más de aviso el traslado es
        preventivo (el propietario no encuentra su espacio ocupado); con menos,
        es forzado. Si el vehículo aún no llega, solo se cambia el plan."""
        if reserva.estado == Estado.CONFIRMADA:
            return "REPLANIFICACION"
        minutos_de_aviso = (inicio_bloque(fecha, bloque) - self.ahora()).total_seconds() / 60
        if minutos_de_aviso >= config.AVISO_REGRESO_MIN:
            return "TRASLADO_PREVENTIVO"
        return "TRASLADO_FORZADO"

    def reacomodar_espacio(self, espacio_id, fecha):
        """Después de que un espacio pierde disponibilidad (bloqueo o cambio de
        plantilla), mueve los vehículos que estaban ahí a otros espacios.
        Devuelve una lista de diccionarios con lo que se hizo."""
        resultados = []
        segmentos_afectados = [s for s in self.pool.segmentos_dia(fecha.isoformat())
                               if s.espacio_id == espacio_id]
        for seg in segmentos_afectados:
            # primer bloque del segmento en que el espacio ya no está disponible
            primer_perdido = None
            for b in range(seg.inicio, seg.fin):
                if not self.pool.disponible(espacio_id, fecha, b):
                    primer_perdido = b
                    break
            if primer_perdido is None:
                continue
            reserva = self.buscar_reserva(seg.reserva_id)
            if not reserva.esta_activa():
                continue
            desde, hasta = primer_perdido, seg.fin
            tipo = self.clasificar_traslado(reserva, fecha, desde)
            self.recortar(reserva, desde, hasta)
            plan = self.motor.planificar(fecha, desde, hasta, reserva.id)
            self.aplicar_plan(reserva, plan, tipo, espacio_anterior=espacio_id)
            if tipo == "TRASLADO_FORZADO":
                # Indicador IRP: el propietario regresó y encontró su espacio ocupado
                self.registrar_evento("REGRESO_CON_ESPACIO_OCUPADO", reserva, espacio_id=espacio_id,
                                      inicio=desde, fin=hasta, motivo="AVISO_INSUFICIENTE",
                                      detalle=f"Aviso menor a {config.AVISO_REGRESO_MIN} min")
            resultados.append({"reserva": reserva, "tipo": tipo, "desde": desde,
                               "hasta": hasta, "plan": plan})
        return resultados

    def revisar_desborde(self, fecha, inicio, fin):
        """Bloques donde ya hay más reservas que espacios: el lema deja de
        cumplirse y alguna custodia terminará en el convenio de respaldo.
        Devuelve [(bloque, d, a), ...]."""
        alertas = []
        for b in range(inicio, fin):
            d = self.pool.capacidad(fecha, b)
            a = self.pool.demanda(fecha, b)
            if a > d:
                alertas.append((b, d, a))
        if alertas:
            self.registrar_evento("ALERTA_DESBORDE", fecha=fecha.isoformat(), inicio=alertas[0][0],
                                  fin=alertas[-1][0] + 1, motivo="DEMANDA_SUPERA_CAPACIDAD",
                                  detalle=f"{len(alertas)} bloques con a(t) > d(t)")
        return alertas

    # ==================================================== cierre de custodia
    def finalizar_custodia(self, reserva, momento):
        """Entrega del vehículo al cliente. Si ocurre antes del fin contratado
        es una liberación anticipada; si ocurre después, se cobra el exceso."""
        if reserva.estado != Estado.EN_CURSO:
            raise ErrorNegocio(f"La reserva {reserva.id} está {reserva.estado}; "
                               "solo se entrega un vehículo recibido (EN_CURSO).", "ESTADO")
        if momento.date() != reserva.dia():
            raise ErrorNegocio("La entrega debe registrarse el mismo día del servicio.", "FECHA")
        segmentos = self.pool.segmentos_de(reserva)
        ultimo_espacio = segmentos[-1].espacio_id if segmentos else ""
        if momento < inicio_bloque(reserva.dia(), reserva.fin):
            resultado = self._cerrar_antes_de_tiempo(reserva, momento)
        else:
            resultado = self._cerrar_a_tiempo_o_con_exceso(reserva, momento, segmentos)

        reserva.cambiar_estado(Estado.FINALIZADA, self.ahora())
        reserva.valor_cobrado = resultado["cobro"]
        reserva.entrega_en = momento_iso(momento)
        reserva.motivo_cierre = resultado["motivo"]
        self.registrar_evento(resultado["tipo"], reserva, espacio_id=ultimo_espacio,
                              valor=resultado["cobro"], motivo=resultado["motivo"],
                              detalle=resultado["detalle"])
        return resultado

    def _cerrar_antes_de_tiempo(self, reserva, momento):
        """Liberación anticipada: se cobra hasta el bloque en curso (completo) y
        el resto del período vuelve al pool."""
        usado_hasta = bloque_de(momento) + 1
        usado_hasta = max(usado_hasta, reserva.inicio + 1)     # al menos un bloque
        usado_hasta = min(usado_hasta, reserva.fin)
        devueltos = reserva.fin - usado_hasta
        if reserva.producto == "B":
            cobro = self.tarifas.cobro_parcial_b(reserva.inicio, usado_hasta)
            regla = "cargo fijo + bloques usados (el bloque en curso se cobra completo)"
        else:
            cobro = reserva.valor_reserva
            regla = "abono prepagado: sin devolución"
        self.recortar(reserva, usado_hasta, reserva.fin)
        return {"tipo": "LIBERACION", "motivo": "LIBERACION_ANTICIPADA", "cobro": cobro,
                "detalle": f"{devueltos} bloques devueltos al pool; {regla}", "exceso_bloques": 0}

    def _cerrar_a_tiempo_o_con_exceso(self, reserva, momento, segmentos):
        """Exceso de tiempo: cada bloque iniciado después del fin paga tarifa B
        con 50 % de recargo."""
        fin_contratado = inicio_bloque(reserva.dia(), reserva.fin)
        minutos = (momento - fin_contratado).total_seconds() / 60
        exceso = math.ceil(minutos / config.MINUTOS_BLOQUE)
        if exceso == 0:
            return {"tipo": "ENTREGA", "motivo": "A_TIEMPO", "cobro": reserva.valor_reserva,
                    "detalle": "Entrega en la hora comprometida", "exceso_bloques": 0}
        recargo = self.tarifas.recargo_exceso(reserva.fin, reserva.fin + exceso)
        self._ubicar_exceso(reserva, exceso, segmentos)
        detalle = (f"{int(minutos)} min de exceso = {exceso} bloque(s) iniciado(s); "
                   f"recargo ${recargo:,}".replace(",", "."))
        return {"tipo": "ENTREGA", "motivo": "EXCESO", "cobro": reserva.valor_reserva + recargo,
                "detalle": detalle, "exceso_bloques": exceso}

    def _ubicar_exceso(self, reserva, bloques, segmentos):
        """Registra dónde estuvo el vehículo durante el exceso: en su mismo
        espacio si seguía libre; si no, donde lo ubique el motor (o en el
        convenio de respaldo si el pool no tenía lugar)."""
        desde = reserva.fin
        hasta = min(reserva.fin + bloques, 48)
        if segmentos:
            ultimo = segmentos[-1]
            sigue_libre = ultimo.fin == desde and ultimo.espacio_id != config.ESPACIO_RESPALDO
            for b in range(desde, hasta):
                if not self.pool.libre(ultimo.espacio_id, reserva.dia(), b, reserva.id):
                    sigue_libre = False
            if sigue_libre:
                ultimo.fin = hasta
                return
        plan = self.motor.planificar(reserva.dia(), desde, hasta, reserva.id)
        anterior = segmentos[-1].espacio_id if segmentos else ""
        self.aplicar_plan(reserva, plan, "EXCESO", espacio_anterior=anterior)

    def limite_recepcion(self, reserva):
        """Momento desde el cual el valet puede recibir el vehículo."""
        return inicio_bloque(reserva.dia(), reserva.inicio) - timedelta(
            minutes=config.RECEPCION_ANTICIPADA_MIN)
