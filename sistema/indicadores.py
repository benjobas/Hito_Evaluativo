"""Indicadores (KPI) del dashboard operacional y económico.

Este módulo solo calcula: recibe un período y filtros y devuelve números y
series. No dibuja ni modifica datos, así que la consola, la interfaz y las
pruebas usan exactamente las mismas fórmulas.

Período y filtros
  * El período [desde, hasta] se aplica sobre la FECHA DE SERVICIO (el día en
    que el vehículo se custodia), no sobre el día en que se hizo la reserva.
  * Los KPI cuentan solo los días ya operados: desde el inicio del período
    hasta hoy (según el reloj). Los días posteriores aún no tienen
    cancelaciones, rechazos ni contingencias, y mezclarlos bajaría todas las
    tasas; los gráficos sí los muestran, como lo ya reservado.
  * Producto: A (abono), B (cupo del día) o ambos. La capacidad ofrecida no se
    filtra por producto: es una sola para los dos.
  * Cancelación y rechazo se miden sobre el Producto B: un día de abono no se
    pide ni se cancela por separado (el abono es un contrato mensual con cupo
    fijo), y contarlo como solicitud atendida diluiría ambas tasas.

Para no recorrer las 42 plantillas y todas las excepciones en cada bloque
(Pool.capacidad), la capacidad d(t) se calcula aquí con índices por espacio y
por fecha, con la misma regla que Pool.disponible: manda la excepción más
reciente y, si no hay, la plantilla.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta

from .modelo import Estado, Excepcion
from .tiempo import VENTANA_FIN, VENTANA_INICIO

BLOQUES = list(range(VENTANA_INICIO, VENTANA_FIN))
HORAS_BLOQUE = 0.5

# Estados que ocupan capacidad: la reserva sigue vendida o ya se usó
VENDIDAS = (Estado.CONFIRMADA, Estado.EN_CURSO, Estado.FINALIZADA)
COMPROMETIDAS = (Estado.CONFIRMADA, Estado.EN_CURSO)

# Motivos de reasignación que genera el propio sistema (no son contingencias)
MOTIVOS_AUTOMATICOS = {"COLOCACION", "ASIGNACION_MANUAL", "EXCESO", "REASIGNACION_MANUAL",
                       "TRASLADO_PLANIFICADO", "TRASLADO_PREVENTIVO", "TRASLADO_FORZADO",
                       "REPLANIFICACION", "RESPALDO"}


# ======================================================== contingencias
def _es_regreso(e):
    """Bloqueo registrado el mismo día del servicio: el propietario vuelve
    antes de lo declarado (un bloqueo con días de anticipación es planificación)."""
    return e.tipo == "ESPACIO_BLOQUEADO" and e.fecha_hora[:10] == e.fecha_servicio


TIPOS_CONTINGENCIA = [
    ("REGRESO", "Regreso del dueño", _es_regreso),
    ("NO_SHOW", "Cliente no llegó", lambda e: e.tipo == "NO_PRESENTACION"),
    ("EXCESO", "Exceso de tiempo", lambda e: e.tipo == "ENTREGA" and e.motivo == "EXCESO"),
    ("DESBORDE", "Desborde del pool", lambda e: e.tipo == "DESBORDE"),
    ("MANUAL", "Reasignación manual",
     lambda e: e.tipo == "REASIGNACION" and e.motivo not in MOTIVOS_AUTOMATICOS),
]


def tipo_contingencia(evento):
    for clave, _, es in TIPOS_CONTINGENCIA:
        if es(evento):
            return clave
    return None


# ================================================= ficha de indicadores
FICHA = [
    {"clave": "utilizacion", "nombre": "Utilización de la capacidad ofrecida", "corto": "Utilización", "unidad": "%",
     "mejor": "alto",
     "definicion": "Parte de las horas-espacio que los propietarios cedieron al pool que quedó "
                   "vendida a clientes.",
     "formula": "U = Σ horas contratadas (reservas confirmadas, en curso o finalizadas) "
                "/ Σ_días Σ_t d(t) × 0,5 h × 100",
     "fuente": "reservas.csv (fecha, inicio, fin, estado) · plantillas.csv y excepciones.csv "
               "para d(t), ventana 07:30-21:00",
     "decision": "Baja (< 60 %): sobra oferta, conviene captar demanda o bajar la tarifa valle. "
                 "Alta (> 85 %) junto con rechazos: inscribir más propietarios o subir la tarifa punta."},
    {"clave": "ingresos", "nombre": "Ingresos", "corto": "Ingresos", "unidad": "$",
     "mejor": "alto",
     "definicion": "Valor cobrado o comprometido por las reservas con servicio en el período, "
                   "incluidas penalizaciones por cancelación tardía y no presentación.",
     "formula": "I = Σ valor_cobrado de las reservas con servicio desde el inicio del período hasta hoy "
                "(las de hoy aún abiertas, a su valor acordado)",
     "fuente": "reservas.csv (valor_cobrado, estado, fecha)",
     "decision": "Se compara con los costos fijos del mes (canon, nómina de valets, seguro y pago "
                 "a propietarios) para saber si el operador cubre su punto de equilibrio."},
    {"clave": "duracion", "nombre": "Duración promedio de la estadía", "corto": "Estadía promedio", "unidad": "h",
     "mejor": None,
     "definicion": "Tiempo real que el vehículo estuvo en custodia, desde que el valet lo recibió "
                   "hasta que lo entregó.",
     "formula": "D = Σ (entrega_en − recepcion_en) / n, sobre las reservas FINALIZADAS del período",
     "fuente": "reservas.csv (recepcion_en, entrega_en, estado)",
     "decision": "Estadías largas favorecen el abono (Producto A); estadías cortas aumentan la "
                 "rotación y las recepciones por valet, lo que pesa en la dotación."},
    {"clave": "cancelacion", "nombre": "Tasa de cancelación", "corto": "Cancelación", "unidad": "%",
     "mejor": "bajo",
     "definicion": "Proporción de las reservas por horas que el cliente canceló antes de su inicio. "
                   "El abono no entra: sus días no se reservan ni cancelan por separado.",
     "formula": "C = reservas por horas CANCELADAS / reservas por horas del período × 100",
     "fuente": "reservas.csv (producto, estado)",
     "decision": "Si sube, el cupo vuelve tarde al pool: revisar el plazo de cancelación gratuita "
                 "(12 h) o exigir prepago en las franjas punta."},
    {"clave": "contingencias", "nombre": "Frecuencia de contingencias", "corto": "Contingencias", "unidad": "por día",
     "mejor": "bajo",
     "definicion": "Incidentes que obligan a reaccionar fuera del plan: regreso anticipado del "
                   "propietario, no presentación, exceso de tiempo, desborde del pool y "
                   "reasignación manual del operador.",
     "formula": "F = eventos de contingencia del período / días de operación transcurridos "
                "(días con d(t) > 0 hasta hoy)",
     "fuente": "eventos.csv (tipo, motivo, fecha_servicio) · capacidad d(t)",
     "decision": "Dimensiona la dotación de valets y el convenio de respaldo; si crece, conviene "
                 "subir el colchón β o el umbral θ de traslado preventivo."},
    {"clave": "rechazo", "nombre": "Tasa de rechazo", "corto": "Rechazo", "unidad": "%",
     "mejor": "bajo",
     "definicion": "Proporción de las solicitudes por horas que el sistema no pudo atender por "
                   "falta de capacidad u otra regla. El abono no entra: tiene un cupo fijo mensual.",
     "formula": "R = solicitudes por horas rechazadas / (rechazadas + reservas por horas) × 100",
     "fuente": "solicitudes_rechazadas.csv y reservas.csv (producto, fecha de servicio)",
     "decision": "Es la demanda insatisfecha: el argumento para sumar propietarios al pool."},
]
FICHA_POR_CLAVE = {f["clave"]: f for f in FICHA}


def _horas_entre(texto_inicio, texto_fin):
    formato = "%Y-%m-%d %H:%M"
    return (datetime.strptime(texto_fin, formato)
            - datetime.strptime(texto_inicio, formato)).total_seconds() / 3600


def miles(numero):
    """1234.5 -> '1.235' (separador de miles chileno)."""
    return f"{numero:,.0f}".replace(",", ".")


def _dias(desde, hasta):
    d = desde
    while d <= hasta:
        yield d
        d += timedelta(days=1)


class Indicadores:
    def __init__(self, sistema):
        self.s = sistema
        self._version = None
        self._capacidad = {}          # fecha_iso -> [d(t) por bloque de la ventana]
        self._resultados = {}         # (filtros, momento) -> resultado

    # ------------------------------------------------------------ períodos
    def rango_historial(self):
        fechas = [r.fecha for r in self.s.repo.reservas]
        if not fechas:
            hoy = self.s.hoy()
            return hoy, hoy
        return date.fromisoformat(min(fechas)), date.fromisoformat(max(fechas))

    def rango(self, clave, hoy=None):
        """Rangos predefinidos del filtro de período, relativos al reloj."""
        hoy = hoy or self.s.hoy()
        if clave == "hoy":
            return hoy, hoy
        if clave == "semana":
            lunes = hoy - timedelta(days=hoy.weekday())
            return lunes, lunes + timedelta(days=6)
        if clave in ("mes", "mes_anterior"):
            primero = hoy.replace(day=1)
            if clave == "mes_anterior":
                primero = (primero - timedelta(days=1)).replace(day=1)
            siguiente = (primero + timedelta(days=32)).replace(day=1)
            return primero, siguiente - timedelta(days=1)
        if clave == "historial":
            return self.rango_historial()
        raise ValueError(f"Período desconocido: {clave}")

    # ----------------------------------------------------------- capacidad
    def _revisar_version(self):
        if self._version != self.s.version:
            self._version = self.s.version
            self._capacidad.clear()
            self._resultados.clear()

    def capacidad_dia(self, fecha):
        """[d(t) para cada bloque de la ventana] con caché por versión de datos."""
        self._revisar_version()
        clave = fecha.isoformat()
        if clave not in self._capacidad:
            self._capacidad[clave] = self._calcular_capacidad(fecha)
        return self._capacidad[clave]

    def _calcular_capacidad(self, fecha):
        fecha_iso = fecha.isoformat()
        plantillas = defaultdict(list)
        for p in self.s.repo.plantillas:
            if p.activa and p.dia_semana == fecha.weekday() \
                    and p.vigente_desde <= fecha_iso <= p.vigente_hasta:
                plantillas[p.espacio_id].append(p)
        excepciones = defaultdict(list)            # en orden de creación
        for x in self.s.repo.excepciones:
            if x.fecha == fecha_iso:
                excepciones[x.espacio_id].append(x)
        d = [0] * len(BLOQUES)
        for espacio_id in self.s.pool.ids_espacios():
            for k, b in enumerate(BLOQUES):
                vigente = None
                for x in excepciones.get(espacio_id, ()):
                    if x.inicio <= b < x.fin:
                        vigente = x
                if vigente is not None:
                    libre = vigente.tipo == Excepcion.LIBERAR
                else:
                    libre = any(p.inicio <= b < p.fin for p in plantillas.get(espacio_id, ()))
                if libre:
                    d[k] += 1
        return d

    # ------------------------------------------------------------- cálculo
    def calcular(self, desde, hasta, producto=None):
        """KPI y series del período. producto: None, 'A' o 'B'.
        Devuelve un diccionario (ver claves abajo)."""
        self._revisar_version()
        ahora = self.s.ahora()
        clave = (desde, hasta, producto, ahora)
        if clave not in self._resultados:
            self._resultados[clave] = self._calcular(desde, hasta, producto, ahora.date())
        return self._resultados[clave]

    def _calcular(self, desde, hasta, producto, hoy):
        d_iso, h_iso = desde.isoformat(), hasta.isoformat()
        corte_iso = min(hasta, hoy).isoformat()          # último día que cuentan los KPI
        en_periodo = lambda f: d_iso <= f <= h_iso                       # noqa: E731
        operado = lambda f: d_iso <= f <= corte_iso                      # noqa: E731
        del_producto = lambda x: not producto or x.producto == producto  # noqa: E731

        reservas = [r for r in self.s.repo.reservas if en_periodo(r.fecha) and del_producto(r)]
        rechazos = [x for x in self.s.repo.solicitudes_rechazadas
                    if en_periodo(x.fecha_servicio) and del_producto(x)]
        contingencias = []
        for e in self.s.repo.eventos:
            if not en_periodo(e.fecha_servicio):
                continue
            if producto and e.producto != producto:
                continue                        # los regresos no son de un producto
            tipo = tipo_contingencia(e)
            if tipo:
                contingencias.append((e, tipo))

        # ---- capacidad y ocupación por día y por bloque
        por_dia = {}
        for r in reservas:
            por_dia.setdefault(r.fecha, []).append(r)
        dias, oferta_total = [], 0
        perfil_d = [0] * len(BLOQUES)
        perfil_v = [0] * len(BLOQUES)
        for dia in _dias(desde, hasta):
            cap = self.capacidad_dia(dia)
            oferta = sum(cap)
            iso = dia.isoformat()
            delia = por_dia.get(iso, [])
            if oferta == 0 and not delia:
                continue                        # fin de semana o día sin pool
            v = [0] * len(BLOQUES)
            ingreso = {"A": 0, "B": 0}
            for r in delia:
                ingreso[r.producto] = ingreso.get(r.producto, 0) + r.valor_cobrado
                if r.estado in VENDIDAS:
                    for k, b in enumerate(BLOQUES):
                        if r.cubre(b):
                            v[k] += 1
            for k in range(len(BLOQUES)):
                perfil_d[k] += cap[k]
                perfil_v[k] += v[k]
            oferta_total += oferta
            dias.append({
                "fecha": dia,
                "futuro": dia > hoy,
                "oferta_h": oferta * HORAS_BLOQUE,
                "vendida_h": sum(v) * HORAS_BLOQUE,
                "utilizacion": 100 * sum(v) / oferta if oferta else None,
                "ingreso_A": ingreso["A"],
                "ingreso_B": ingreso["B"],
                "reservas": len(delia),
                "canceladas": sum(1 for r in delia if r.estado == Estado.CANCELADA),
                "contingencias": sum(1 for e, _ in contingencias if e.fecha_servicio == iso),
                "rechazos": sum(1 for x in rechazos if x.fecha_servicio == iso),
            })
        n_dias = len(dias)
        perfil = [{"bloque": b,
                   "capacidad": perfil_d[k] / n_dias if n_dias else 0,
                   "vendida": perfil_v[k] / n_dias if n_dias else 0}
                  for k, b in enumerate(BLOQUES)]

        # ---- KPI: solo los días ya operados (hasta hoy)
        operadas = [r for r in reservas if operado(r.fecha)]
        posteriores = [r for r in reservas if r.fecha > corte_iso]
        vendidas = [r for r in operadas if r.estado in VENDIDAS]
        horas_vendidas = sum((r.fin - r.inicio) * HORAS_BLOQUE for r in vendidas)
        horas_ofrecidas = sum(x["oferta_h"] for x in dias if not x["futuro"])
        finalizadas = [r for r in operadas if r.estado == Estado.FINALIZADA
                       and r.recepcion_en and r.entrega_en]
        horas_custodia = sum(_horas_entre(r.recepcion_en, r.entrega_en) for r in finalizadas)
        contratadas = sum((r.fin - r.inicio) * HORAS_BLOQUE for r in finalizadas)
        ingreso = sum(r.valor_cobrado for r in operadas)
        reservado = sum(r.valor_cobrado for r in posteriores if r.estado in COMPROMETIDAS)
        transcurridos = sum(1 for x in dias if not x["futuro"] and x["oferta_h"] > 0)
        contingencias_kpi = [c for c in contingencias if operado(c[0].fecha_servicio)]
        # cancelación y rechazo: solo Producto B (ver docstring del módulo)
        aplica_b = producto in (None, "B")
        por_horas = [r for r in operadas if r.producto == "B"] if aplica_b else []
        canceladas = sum(1 for r in por_horas if r.estado == Estado.CANCELADA)
        no_show = sum(1 for r in por_horas if r.estado == Estado.NO_PRESENTADA)
        rechazadas = sum(1 for x in rechazos if x.producto == "B" and operado(x.fecha_servicio)) \
            if aplica_b else 0
        solicitudes = rechazadas + len(por_horas)

        def razon(a, b, factor=1):
            return factor * a / b if b else None

        kpis = {
            "utilizacion": {"valor": razon(horas_vendidas, horas_ofrecidas, 100),
                            "numerador": horas_vendidas, "denominador": horas_ofrecidas,
                            "detalle": f"{miles(horas_vendidas)} h vendidas de "
                                       f"{miles(horas_ofrecidas)} h ofrecidas"},
            "ingresos": {"valor": ingreso if operadas or transcurridos else None,
                         "numerador": ingreso, "denominador": None, "reservado": reservado,
                         "detalle": None},
            "duracion": {"valor": razon(horas_custodia, len(finalizadas)),
                         "numerador": horas_custodia, "denominador": len(finalizadas),
                         "contratada": razon(contratadas, len(finalizadas)),
                         "detalle": f"{len(finalizadas)} estadías finalizadas"},
            "cancelacion": {"valor": razon(canceladas, len(por_horas), 100),
                            "numerador": canceladas, "denominador": len(por_horas),
                            "no_show": razon(no_show, len(por_horas), 100), "aplica": aplica_b,
                            "detalle": f"{canceladas} de {len(por_horas)} reservas por horas"},
            "contingencias": {"valor": razon(len(contingencias_kpi), transcurridos),
                              "numerador": len(contingencias_kpi), "denominador": transcurridos,
                              "detalle": f"{len(contingencias_kpi)} en {transcurridos} días de operación"},
            "rechazo": {"valor": razon(rechazadas, solicitudes, 100), "aplica": aplica_b,
                        "numerador": rechazadas, "denominador": solicitudes,
                        "detalle": f"{rechazadas} de {solicitudes} solicitudes por horas"},
        }
        por_tipo = {clave: 0 for clave, _, _ in TIPOS_CONTINGENCIA}
        for _, tipo in contingencias_kpi:
            por_tipo[tipo] += 1

        return {
            "desde": desde, "hasta": hasta, "producto": producto, "hoy": hoy,
            "corte": min(hasta, hoy),
            "kpis": kpis,
            "dias": dias,
            "perfil": perfil,
            "contingencias": [(nombre, por_tipo[clave]) for clave, nombre, _ in TIPOS_CONTINGENCIA],
            "reservas": len(reservas),
        }
