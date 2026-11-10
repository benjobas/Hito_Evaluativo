"""Entidades del dominio.

Cada clase corresponde a un archivo CSV (una tabla) y sabe:
  * a_fila():      convertirse en un diccionario {columna: texto} para el CSV;
  * desde_fila():  reconstruirse a partir de una fila leída del CSV.

Las horas se guardan en el CSV como texto 'HH:MM' (fácil de leer y de
analizar en la Entrega 3), pero dentro del programa se usan como número de
bloque de 30 minutos (ver tiempo.py), porque así es simple comparar y recorrer
períodos.
"""
from dataclasses import dataclass
from datetime import date

from .errores import ErrorNegocio
from .tiempo import bloque_a_hora, hora_a_bloque, momento_iso


# ------------------------------------------------ ayudas de conversión
def texto_a_entero(texto):
    return int(texto) if texto else 0


def texto_a_bool(texto):
    return texto == "1"


def bool_a_texto(valor):
    return "1" if valor else "0"


# ================================================================ actores

@dataclass
class Propietario:
    id: str
    nombre: str
    telefono: str
    espacio_id: str

    COLUMNAS = ["id", "nombre", "telefono", "espacio_id"]

    def a_fila(self):
        return {"id": self.id, "nombre": self.nombre, "telefono": self.telefono,
                "espacio_id": self.espacio_id}

    @staticmethod
    def desde_fila(f):
        return Propietario(f["id"], f["nombre"], f["telefono"], f["espacio_id"])


@dataclass
class Espacio:
    id: str
    nivel: str
    propietario_id: str
    activo: bool

    COLUMNAS = ["id", "nivel", "propietario_id", "activo"]

    def a_fila(self):
        return {"id": self.id, "nivel": self.nivel, "propietario_id": self.propietario_id,
                "activo": bool_a_texto(self.activo)}

    @staticmethod
    def desde_fila(f):
        return Espacio(f["id"], f["nivel"], f["propietario_id"], texto_a_bool(f["activo"]))


@dataclass
class Cliente:
    id: str
    nombre: str
    telefono: str
    patente: str

    COLUMNAS = ["id", "nombre", "telefono", "patente"]

    def a_fila(self):
        return {"id": self.id, "nombre": self.nombre, "telefono": self.telefono,
                "patente": self.patente}

    @staticmethod
    def desde_fila(f):
        return Cliente(f["id"], f["nombre"], f["telefono"], f["patente"])


# ================================================== oferta del propietario

@dataclass
class Plantilla:
    """Ausencia habitual del propietario: un día de la semana y un horario,
    vigente entre dos fechas. Es la oferta base del espacio."""
    id: str
    espacio_id: str
    dia_semana: int          # 0 = lunes ... 6 = domingo
    inicio: int              # bloque
    fin: int                 # bloque (no incluido)
    vigente_desde: str       # 'AAAA-MM-DD'
    vigente_hasta: str
    activa: bool
    creada_en: str

    COLUMNAS = ["id", "espacio_id", "dia_semana", "inicio", "fin", "vigente_desde",
                "vigente_hasta", "activa", "creada_en"]

    def aplica(self, fecha, bloque):
        """¿Esta plantilla cede el espacio en esa fecha y bloque?"""
        if not self.activa or self.dia_semana != fecha.weekday():
            return False
        if not self.inicio <= bloque < self.fin:
            return False
        return self.vigente_desde <= fecha.isoformat() <= self.vigente_hasta

    def a_fila(self):
        return {"id": self.id, "espacio_id": self.espacio_id, "dia_semana": self.dia_semana,
                "inicio": bloque_a_hora(self.inicio), "fin": bloque_a_hora(self.fin),
                "vigente_desde": self.vigente_desde, "vigente_hasta": self.vigente_hasta,
                "activa": bool_a_texto(self.activa), "creada_en": self.creada_en}

    @staticmethod
    def desde_fila(f):
        return Plantilla(f["id"], f["espacio_id"], texto_a_entero(f["dia_semana"]),
                         hora_a_bloque(f["inicio"]), hora_a_bloque(f["fin"]),
                         f["vigente_desde"], f["vigente_hasta"], texto_a_bool(f["activa"]),
                         f["creada_en"])


@dataclass
class Excepcion:
    """Cambio puntual sobre la plantilla: liberar o bloquear un período de un
    día. Si dos excepciones cubren el mismo bloque, manda la más reciente."""
    id: str
    espacio_id: str
    fecha: str
    inicio: int
    fin: int
    tipo: str                # LIBERAR o BLOQUEAR
    motivo: str
    aviso_min: int           # anticipación con que se avisó (solo bloqueos)
    creada_en: str

    LIBERAR = "LIBERAR"
    BLOQUEAR = "BLOQUEAR"
    COLUMNAS = ["id", "espacio_id", "fecha", "inicio", "fin", "tipo", "motivo", "aviso_min",
                "creada_en"]

    def cubre(self, espacio_id, fecha, bloque):
        return (self.espacio_id == espacio_id and self.fecha == fecha.isoformat()
                and self.inicio <= bloque < self.fin)

    def a_fila(self):
        return {"id": self.id, "espacio_id": self.espacio_id, "fecha": self.fecha,
                "inicio": bloque_a_hora(self.inicio), "fin": bloque_a_hora(self.fin),
                "tipo": self.tipo, "motivo": self.motivo, "aviso_min": self.aviso_min,
                "creada_en": self.creada_en}

    @staticmethod
    def desde_fila(f):
        return Excepcion(f["id"], f["espacio_id"], f["fecha"], hora_a_bloque(f["inicio"]),
                         hora_a_bloque(f["fin"]), f["tipo"], f["motivo"],
                         texto_a_entero(f["aviso_min"]), f["creada_en"])


# ================================================================ reservas

class Estado:
    """Estados de una reserva y transiciones permitidas (máquina de estados).

        CONFIRMADA --> EN_CURSO --> FINALIZADA
            |-------> CANCELADA
            |-------> NO_PRESENTADA
    """
    CONFIRMADA = "CONFIRMADA"        # aceptada; cupo garantizado por el pool
    EN_CURSO = "EN_CURSO"            # vehículo recibido por el valet
    FINALIZADA = "FINALIZADA"        # vehículo entregado
    CANCELADA = "CANCELADA"
    NO_PRESENTADA = "NO_PRESENTADA"

    ACTIVOS = [CONFIRMADA, EN_CURSO]
    TRANSICIONES = {
        CONFIRMADA: [EN_CURSO, CANCELADA, NO_PRESENTADA],
        EN_CURSO: [FINALIZADA],
        FINALIZADA: [],
        CANCELADA: [],
        NO_PRESENTADA: [],
    }


@dataclass
class Reserva:
    """Contrato de custodia: el cliente compra un período, no un espacio.
    El espacio físico se registra aparte, en los segmentos de asignación."""
    id: str
    cliente_id: str
    patente: str
    producto: str            # 'A' abono mensual | 'B' cupo del día
    fecha: str
    inicio: int
    fin: int
    estado: str
    valor_reserva: int       # precio acordado al confirmar
    valor_cobrado: int       # valor final de la operación (penalización, exceso...)
    abono_id: str
    creada_en: str
    actualizada_en: str
    recepcion_en: str
    entrega_en: str
    motivo_cierre: str

    COLUMNAS = ["id", "cliente_id", "patente", "producto", "fecha", "inicio", "fin", "estado",
                "valor_reserva", "valor_cobrado", "abono_id", "creada_en", "actualizada_en",
                "recepcion_en", "entrega_en", "motivo_cierre"]

    def esta_activa(self):
        return self.estado in Estado.ACTIVOS

    def dia(self):
        return date.fromisoformat(self.fecha)

    def cubre(self, bloque):
        return self.inicio <= bloque < self.fin

    def cambiar_estado(self, nuevo, momento):
        """Rechaza cualquier transición no prevista (RN04: estados coherentes)."""
        if nuevo not in Estado.TRANSICIONES[self.estado]:
            raise ErrorNegocio(
                f"La reserva {self.id} está {self.estado} y no puede pasar a {nuevo}.", "ESTADO")
        self.estado = nuevo
        self.actualizada_en = momento_iso(momento)

    def a_fila(self):
        return {"id": self.id, "cliente_id": self.cliente_id, "patente": self.patente,
                "producto": self.producto, "fecha": self.fecha,
                "inicio": bloque_a_hora(self.inicio), "fin": bloque_a_hora(self.fin),
                "estado": self.estado, "valor_reserva": self.valor_reserva,
                "valor_cobrado": self.valor_cobrado, "abono_id": self.abono_id,
                "creada_en": self.creada_en, "actualizada_en": self.actualizada_en,
                "recepcion_en": self.recepcion_en, "entrega_en": self.entrega_en,
                "motivo_cierre": self.motivo_cierre}

    @staticmethod
    def desde_fila(f):
        return Reserva(f["id"], f["cliente_id"], f["patente"], f["producto"], f["fecha"],
                       hora_a_bloque(f["inicio"]), hora_a_bloque(f["fin"]), f["estado"],
                       texto_a_entero(f["valor_reserva"]), texto_a_entero(f["valor_cobrado"]),
                       f["abono_id"], f["creada_en"], f["actualizada_en"], f["recepcion_en"],
                       f["entrega_en"], f["motivo_cierre"])


@dataclass
class Segmento:
    """Tramo de una reserva ubicado en un espacio concreto. Una reserva puede
    tener varios segmentos: cada traslado del valet abre uno nuevo."""
    id: str
    reserva_id: str
    espacio_id: str
    fecha: str
    inicio: int
    fin: int
    motivo: str
    vigente: bool
    creado_en: str

    COLUMNAS = ["id", "reserva_id", "espacio_id", "fecha", "inicio", "fin", "motivo",
                "vigente", "creado_en"]

    def a_fila(self):
        return {"id": self.id, "reserva_id": self.reserva_id, "espacio_id": self.espacio_id,
                "fecha": self.fecha, "inicio": bloque_a_hora(self.inicio),
                "fin": bloque_a_hora(self.fin), "motivo": self.motivo,
                "vigente": bool_a_texto(self.vigente), "creado_en": self.creado_en}

    @staticmethod
    def desde_fila(f):
        return Segmento(f["id"], f["reserva_id"], f["espacio_id"], f["fecha"],
                        hora_a_bloque(f["inicio"]), hora_a_bloque(f["fin"]), f["motivo"],
                        texto_a_bool(f["vigente"]), f["creado_en"])


@dataclass
class Abono:
    id: str
    cliente_id: str
    patente: str
    mes: str                 # 'AAAA-MM'
    dias: int
    valor: int
    estado: str
    creado_en: str

    COLUMNAS = ["id", "cliente_id", "patente", "mes", "dias", "valor", "estado", "creado_en"]

    def a_fila(self):
        return {"id": self.id, "cliente_id": self.cliente_id, "patente": self.patente,
                "mes": self.mes, "dias": self.dias, "valor": self.valor, "estado": self.estado,
                "creado_en": self.creado_en}

    @staticmethod
    def desde_fila(f):
        return Abono(f["id"], f["cliente_id"], f["patente"], f["mes"], texto_a_entero(f["dias"]),
                     texto_a_entero(f["valor"]), f["estado"], f["creado_en"])


# ================================================================ historial

@dataclass
class Evento:
    """Bitácora histórica: cada cambio relevante deja una fila (RT04).
    Aquí las horas ya vienen como texto, porque un evento puede no tenerlas."""
    id: str
    fecha_hora: str
    tipo: str
    motivo: str
    reserva_id: str
    espacio_id: str
    propietario_id: str
    cliente_id: str
    producto: str
    fecha_servicio: str
    hora_inicio: str
    hora_fin: str
    estado_reserva: str
    valor: int
    detalle: str

    COLUMNAS = ["id", "fecha_hora", "tipo", "motivo", "reserva_id", "espacio_id",
                "propietario_id", "cliente_id", "producto", "fecha_servicio", "hora_inicio",
                "hora_fin", "estado_reserva", "valor", "detalle"]

    def a_fila(self):
        return {"id": self.id, "fecha_hora": self.fecha_hora, "tipo": self.tipo,
                "motivo": self.motivo, "reserva_id": self.reserva_id, "espacio_id": self.espacio_id,
                "propietario_id": self.propietario_id, "cliente_id": self.cliente_id,
                "producto": self.producto, "fecha_servicio": self.fecha_servicio,
                "hora_inicio": self.hora_inicio, "hora_fin": self.hora_fin,
                "estado_reserva": self.estado_reserva, "valor": self.valor, "detalle": self.detalle}

    @staticmethod
    def desde_fila(f):
        return Evento(f["id"], f["fecha_hora"], f["tipo"], f["motivo"], f["reserva_id"],
                      f["espacio_id"], f["propietario_id"], f["cliente_id"], f["producto"],
                      f["fecha_servicio"], f["hora_inicio"], f["hora_fin"], f["estado_reserva"],
                      texto_a_entero(f["valor"]), f["detalle"])


@dataclass
class SolicitudRechazada:
    """Solicitud no atendida: la métrica que justifica sumar propietarios."""
    id: str
    fecha_hora: str
    cliente_id: str
    producto: str
    fecha_servicio: str
    hora_inicio: str
    hora_fin: str
    motivo: str
    detalle: str

    COLUMNAS = ["id", "fecha_hora", "cliente_id", "producto", "fecha_servicio", "hora_inicio",
                "hora_fin", "motivo", "detalle"]

    def a_fila(self):
        return {"id": self.id, "fecha_hora": self.fecha_hora, "cliente_id": self.cliente_id,
                "producto": self.producto, "fecha_servicio": self.fecha_servicio,
                "hora_inicio": self.hora_inicio, "hora_fin": self.hora_fin,
                "motivo": self.motivo, "detalle": self.detalle}

    @staticmethod
    def desde_fila(f):
        return SolicitudRechazada(f["id"], f["fecha_hora"], f["cliente_id"], f["producto"],
                                  f["fecha_servicio"], f["hora_inicio"], f["hora_fin"],
                                  f["motivo"], f["detalle"])
