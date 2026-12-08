"""Vocabulario y piezas comunes de la interfaz gráfica.

Los CSV guardan códigos (EN_CURSO, SIN_CAPACIDAD, TRASLADO_PLANIFICADO...)
porque son estables y fáciles de analizar. En pantalla se muestran con
palabras: este módulo hace esa traducción en un solo lugar, para que toda la
interfaz hable igual. Las reglas de negocio no se escriben en párrafos bajo
cada formulario: se ofrecen en un ícono ⓘ que se muestra al pasar el mouse.
"""
import tkinter as tk
from tkinter import ttk

# ------------------------------------------------------------ vocabulario
ESTADOS = {"CONFIRMADA": "Confirmada", "EN_CURSO": "En curso", "FINALIZADA": "Finalizada",
           "CANCELADA": "Cancelada", "NO_PRESENTADA": "No llegó"}

PRODUCTOS = {"A": "Abono", "B": "Por horas"}

EVENTOS = {"CREACION": "Reserva creada", "ABONO_CONTRATADO": "Abono contratado",
           "ASIGNACION": "Espacio asignado", "REASIGNACION": "Traslado",
           "RECEPCION": "Vehículo recibido", "ENTREGA": "Vehículo entregado",
           "LIBERACION": "Retiro anticipado", "CANCELACION": "Cancelación",
           "NO_PRESENTACION": "No llegó", "ESPACIO_LIBERADO": "Dueño liberó espacio",
           "ESPACIO_BLOQUEADO": "Dueño recuperó espacio", "PLANTILLA_DEFINIDA": "Plantilla nueva",
           "REGRESO_CON_ESPACIO_OCUPADO": "Dueño volvió con su espacio ocupado",
           "DESBORDE": "Desborde del pool", "ALERTA_DESBORDE": "Alerta de desborde"}

# Motivos de eventos, segmentos y rechazos. "" = no agrega información.
MOTIVOS = {"PRODUCTO_A": "", "PRODUCTO_B": "", "VALET": "", "NO_SHOW": "",
           "LIBERACION_ANTICIPADA": "", "EXCEPCION_PUNTUAL": "",
           "COLOCACION": "automático", "ASIGNACION_MANUAL": "manual", "REASIGNACION_MANUAL": "manual",
           "TRASLADO_PLANIFICADO": "planificado", "TRASLADO_PREVENTIVO": "preventivo",
           "TRASLADO_FORZADO": "forzado", "REPLANIFICACION": "replanificación",
           "RESPALDO": "a la playa vecina", "EXCESO": "con exceso de tiempo", "A_TIEMPO": "a tiempo",
           "AVISO_INSUFICIENTE": "aviso tardío", "SIN_ESPACIO_EN_POOL": "sin espacio en el pool",
           "DEMANDA_SUPERA_CAPACIDAD": "más reservas que espacios",
           "SIN_CAPACIDAD": "Sin capacidad", "ANTICIPACION": "Sin anticipación suficiente",
           "SUPERPOSICION": "Ya tenía reserva en ese horario", "SIN_CUPOS": "Sin cupos de abono",
           "FUERA_DE_VENTANA": "Fuera del horario de servicio"}


SEGMENTOS = {"COLOCACION": "Asignación automática", "ASIGNACION_MANUAL": "Asignación manual",
             "REASIGNACION_MANUAL": "Traslado manual", "TRASLADO_PLANIFICADO": "Traslado planificado",
             "TRASLADO_PREVENTIVO": "Traslado preventivo", "TRASLADO_FORZADO": "Traslado forzado",
             "REPLANIFICACION": "Replanificación", "RESPALDO": "Playa vecina", "EXCESO": "Exceso de tiempo"}


def como_llego(codigo):
    """Motivo de un segmento (tramo en un espacio) en palabras."""
    return SEGMENTOS.get(codigo, legible(codigo))


def legible(codigo):
    """'SIN_ESPACIO' -> 'Sin espacio'. Respaldo para códigos sin traducción."""
    if not codigo:
        return ""
    if codigo.isupper() or "_" in codigo:
        return codigo.replace("_", " ").capitalize()
    return codigo


def estado(codigo):
    return ESTADOS.get(codigo, legible(codigo))


def producto(codigo):
    return PRODUCTOS.get(codigo, codigo)


def motivo(codigo):
    return MOTIVOS[codigo] if codigo in MOTIVOS else legible(codigo)


def evento(tipo, motivo_codigo):
    """Tipo y motivo de un evento en una sola frase corta."""
    texto = EVENTOS.get(tipo, legible(tipo))
    extra = motivo(motivo_codigo)
    return f"{texto} ({extra.lower()})" if extra else texto


def detalle_evento(e):
    """Detalle de un evento para la bitácora en pantalla. El CSV guarda el texto
    completo; aquí se omite lo que ya dicen las otras columnas."""
    d = e.detalle or ""
    if e.tipo == "RECEPCION":
        return ""                                        # el evento y la reserva ya lo dicen
    if e.tipo == "CREACION" and e.fecha_servicio:
        return f"Para el {fecha_corta(e.fecha_servicio)}, {e.hora_inicio}-{e.hora_fin}"
    if e.tipo == "ABONO_CONTRATADO" and ": " in d:
        return d.split(": ", 1)[1]                       # 'AB0001 cliente C0001: 20 días' -> '20 días'
    if e.tipo == "ESPACIO_LIBERADO" and d.split(" ")[0].isdigit():
        return f"{int(d.split(' ')[0]) / 2:g} h más para el pool"
    if e.tipo == "ALERTA_DESBORDE":
        return d.replace("bloques con a(t) > d(t)", "medias horas con más reservas que espacios")
    if "->" in d:                                        # 'E27 -> E28 (13:00-15:00)'
        return d.replace("- ->", "sin asignar ›").replace("->", "›")
    return d


def estado_espacio(texto):
    """Traduce Pool.estado_espacio: 'OCUPADO (R0758)' -> 'Ocupado · R0758'."""
    if texto.startswith("OCUPADO"):
        return "Ocupado · " + texto[texto.find("(") + 1:texto.find(")")]
    return {"LIBERADO (libre)": "Libre", "EN USO DEL PROPIETARIO": "En uso del dueño",
            "BLOQUEADO POR PROPIETARIO": "Recuperado por el dueño",
            "INACTIVO": "Inactivo"}.get(texto, legible(texto))


def fecha_corta(texto_iso):
    """'2026-11-16 09:15' -> '16-11 09:15'; '2026-11-16' -> '16-11-2026'."""
    if len(texto_iso) > 10:
        return f"{texto_iso[8:10]}-{texto_iso[5:7]} {texto_iso[11:16]}"
    return f"{texto_iso[8:10]}-{texto_iso[5:7]}-{texto_iso[:4]}" if texto_iso else ""


# ------------------------------------------------------------ ayuda ⓘ
class Tooltip:
    """Muestra un texto en un recuadro flotante mientras el mouse está encima."""

    def __init__(self, widget, texto, ancho=360):
        self.widget, self.texto, self.ancho = widget, texto, ancho
        self.ventana = None
        widget.bind("<Enter>", self.mostrar, add="+")
        widget.bind("<Leave>", self.ocultar, add="+")

    def mostrar(self, _evento=None):
        texto = self.texto() if callable(self.texto) else self.texto
        if self.ventana or not texto:
            return
        x = self.widget.winfo_rootx() + 12
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.ventana = tk.Toplevel(self.widget)
        self.ventana.wm_overrideredirect(True)
        self.ventana.wm_geometry(f"+{x}+{y}")
        tk.Label(self.ventana, text=texto, justify="left", wraplength=self.ancho, bg="#ffffff",
                 fg="#191919", relief="solid", bd=1, padx=8, pady=6,
                 font=("Segoe UI", 9)).pack()

    def ocultar(self, _evento=None):
        if self.ventana:
            self.ventana.destroy()
            self.ventana = None


def icono_ayuda(padre, texto, **opciones):
    """Un ⓘ pequeño con su texto de ayuda."""
    lbl = ttk.Label(padre, text="ⓘ", style="Ayuda.TLabel", cursor="question_arrow", **opciones)
    Tooltip(lbl, texto)
    return lbl


def caja(padre, titulo, ayuda=None, padding=8):
    """LabelFrame cuyo título lleva un ⓘ con las reglas de esa acción."""
    if not ayuda:
        return ttk.LabelFrame(padre, text=titulo, padding=padding)
    cabecera = ttk.Frame(padre)
    ttk.Label(cabecera, text=titulo).pack(side="left")
    icono_ayuda(cabecera, ayuda).pack(side="left", padx=(4, 0))
    return ttk.LabelFrame(padre, labelwidget=cabecera, padding=padding)
