"""Dashboard operacional y económico (Tkinter + Matplotlib).

Igual que el resto de la interfaz, aquí solo se dibuja: todos los números
vienen de sistema/indicadores.py. El panel se recalcula solo cada vez que la
aplicación se refresca (después de cada operación, al avanzar el reloj o al
abrir la pestaña), así que una reserva, una cancelación o un bloqueo hecho en
otra pestaña se ve de inmediato en los KPI y en los gráficos, sin reconstruir
nada a mano.

Se usa Matplotlib incrustado en Tkinter con FigureCanvasTkAgg; la figura se
crea con matplotlib.figure.Figure (no con pyplot) para que no abra ventanas
sueltas ni acumule memoria en cada actualización.
"""
import math
import os
import tkinter as tk
from tkinter import filedialog, ttk

import matplotlib
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from comun import Tooltip
from consola import pesos
from sistema.indicadores import FICHA, FICHA_POR_CLAVE, miles
from sistema.tiempo import bloque_a_hora, mostrar_fecha, texto_rango

BASE = os.path.dirname(os.path.abspath(__file__))
CARPETA_FIGURAS = os.path.join(os.path.dirname(BASE), "analisis", "figuras")

# -------------------------------------------------------------- estética
# Paleta validada (dataviz): un color fijo por producto, tinta de texto
# neutra y grilla en línea fina. El color sigue a la entidad, no al orden.
AZUL = "#257de0"          # producto A · serie única de cada gráfico
NARANJA = "#f47230"       # producto B
NEUTRO = "#8c8c8c"        # capacidad ofrecida (referencia)
TINTA = "#191919"
TINTA_2 = "#666666"
GRILLA = "#e7e7e7"
EJE = "#c2c2c2"
MEJORA = "#006c10"
EMPEORA = "#dc3c3d"
FONDO_TARJETA = "#ffffff"
BORDE_TARJETA = "#e4e4e7"

matplotlib.rcParams.update({
    "font.family": ["Segoe UI", "DejaVu Sans"],
    "font.size": 9,
    "axes.edgecolor": EJE,
    "axes.labelcolor": TINTA_2,
    "axes.titlesize": 10,
    "axes.titleweight": "semibold",
    "axes.titlecolor": TINTA,
    "axes.titlelocation": "left",
    "xtick.color": TINTA_2,
    "ytick.color": TINTA_2,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 8,
    "legend.frameon": False,
})

PERIODOS = [("mes", "Mes del reloj"), ("semana", "Semana del reloj"), ("hoy", "Hoy"),
            ("mes_anterior", "Mes anterior"), ("historial", "Todo el historial"),
            ("personalizado", "Personalizado")]
PRODUCTOS = [(None, "Todos"), ("A", "Abono"), ("B", "Por horas")]


def dec(valor, decimales=1):
    """12.345 -> '12,3' (coma decimal)."""
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def texto_kpi(clave, valor):
    if valor is None:
        return "—"
    if clave == "ingresos":
        return pesos(valor)
    if clave == "duracion":
        return f"{dec(valor, 2)} h"
    if clave == "contingencias":
        return f"{dec(valor, 2)} / día"
    return f"{dec(valor, 1)} %"


def texto_delta(clave, delta):
    if clave == "ingresos":
        return ("+" if delta > 0 else "−") + pesos(abs(delta))
    if clave == "duracion":
        return f"{'+' if delta > 0 else '−'}{dec(abs(delta) * 60, 1)} min"
    if clave == "contingencias":
        return f"{'+' if delta > 0 else '−'}{dec(abs(delta), 3)} / día"
    return f"{'+' if delta > 0 else '−'}{dec(abs(delta), 2)} pp"


def dias_texto(n, adjetivo=""):
    """1 -> '1 día operado'; 11 -> '11 días operados'."""
    plural = n != 1
    return f"{n} día{'s' if plural else ''}" + (f" {adjetivo}{'s' if plural else ''}" if adjetivo else "")


def pesos_eje(valor, _pos=None):
    if abs(valor) >= 1_000_000:
        return f"${dec(valor / 1_000_000, 1)} M"
    if abs(valor) >= 1_000:
        return f"${dec(valor / 1_000, 0)} mil"
    return f"${dec(valor, 0)}"


def sub_kpi(clave, k):
    """Una línea corta con la base del cálculo."""
    if clave == "utilizacion":
        return f"{miles(k['numerador'])} de {miles(k['denominador'])} h"
    if clave == "ingresos":
        return f"+ {pesos_eje(k['reservado'])} ya reservado después" if k["reservado"] else "cobrado"
    if clave == "duracion":
        return f"{miles(k['denominador'])} estadías"
    if clave in ("cancelacion", "rechazo") and not k["aplica"]:
        return "no aplica al abono"
    if clave == "cancelacion":
        return f"{miles(k['numerador'])} de {miles(k['denominador'])} reservas por horas"
    if clave == "contingencias":
        return f"{miles(k['numerador'])} en {dias_texto(k['denominador'])}"
    return f"{miles(k['numerador'])} de {miles(k['denominador'])} solicitudes por horas"


# ======================================================================
#  Tarjeta de KPI
# ======================================================================
class Tarjeta(tk.Frame):
    """Una tarjeta por KPI.

    Las etiquetas se crean con width=1: así el ancho que piden NO depende del
    texto, y el ancho de la tarjeta lo decide solo la grilla (6 columnas
    iguales). Sin esto había un ciclo: al cortarse un texto en dos líneas la
    etiqueta pedía menos ancho, las columnas uniformes se encogían, el texto
    volvía a caber en una línea, pedía más ancho... y Tk oscilaba hasta caerse
    (pasaba con la duración promedio al filtrar por el producto A)."""

    def __init__(self, padre, ficha):
        super().__init__(padre, bg=FONDO_TARJETA, highlightbackground=BORDE_TARJETA,
                         highlightthickness=1, padx=10, pady=8)
        self.ficha = ficha
        self.ancho = None

        def etiqueta(**opciones):
            lbl = tk.Label(self, bg=FONDO_TARJETA, anchor="w", justify="left", width=1, **opciones)
            lbl.pack(fill="x")
            return lbl

        self.nombre = etiqueta(text=ficha["corto"] + "  ⓘ", fg=TINTA_2, font=("Segoe UI", 9))
        Tooltip(self.nombre, f"{ficha['nombre']} ({ficha['unidad']})\n{ficha['definicion']}\n\n"
                             f"{ficha['formula']}\n\n▲▼ cambio desde la actualización anterior.")
        self.valor = etiqueta(fg=TINTA, font=("Segoe UI Semibold", 18))
        self.sub = etiqueta(fg=TINTA_2, font=("Segoe UI", 8))
        self.delta = etiqueta(fg=TINTA_2, font=("Segoe UI", 8))
        self.bind("<Configure>", self._ajustar)

    def _ajustar(self, evento):
        """Corta las líneas al ancho disponible; solo cambia el alto, nunca el ancho."""
        if evento.width == self.ancho:
            return
        self.ancho = evento.width
        for lbl in (self.nombre, self.sub, self.delta):
            lbl.configure(wraplength=max(80, evento.width - 24))

    def mostrar(self, kpi, anterior):
        clave = self.ficha["clave"]
        self.valor.configure(text=texto_kpi(clave, kpi["valor"]))
        self.sub.configure(text=sub_kpi(clave, kpi))
        if anterior is None or kpi["valor"] is None or anterior == kpi["valor"] \
                or abs(kpi["valor"] - anterior) < 1e-9:
            self.delta.configure(text=" ", fg=TINTA_2)
            return
        delta = kpi["valor"] - anterior
        flecha = "▲" if delta > 0 else "▼"
        mejor = self.ficha["mejor"]
        if mejor is None:
            color = TINTA_2
        else:
            color = MEJORA if (delta > 0) == (mejor == "alto") else EMPEORA
        self.delta.configure(text=f"{flecha} {texto_delta(clave, delta)}", fg=color)


# ======================================================================
#  Panel completo
# ======================================================================
class PanelDashboard(ttk.Frame):
    """Filtros, KPI, gráficos, ficha y tabla por día.
    `app` debe ofrecer: s (Sistema), ejecutar(accion), fecha(texto) y refrescar()."""

    def __init__(self, padre, app, abrir_ventana=None):
        super().__init__(padre)
        self.app = app
        self.s = app.s
        self.personalizado = None            # (desde, hasta) del período personalizado
        self.clave_dibujada = None
        self.filtros_previos = None
        self.valores_ultimos = None
        self.valores_anteriores = None
        self.resultado = None

        self._barra_filtros(abrir_ventana)

        # período que cuentan los KPI y, a la derecha, el detalle del punto bajo el mouse
        estado = ttk.Frame(self)
        estado.pack(fill="x", pady=(6, 8))
        self.resumen = tk.StringVar()
        ttk.Label(estado, textvariable=self.resumen, style="Sub2.TLabel").pack(side="left")
        self.aviso = tk.StringVar()
        ttk.Label(estado, textvariable=self.aviso, style="Alerta.TLabel").pack(side="left", padx=(12, 0))
        self.info = tk.StringVar()
        ttk.Label(estado, textvariable=self.info, style="Info.TLabel").pack(side="right")

        fila = ttk.Frame(self)
        fila.pack(fill="x")
        self.tarjetas = {}
        for i, ficha in enumerate(FICHA):
            t = Tarjeta(fila, ficha)
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0))
            fila.columnconfigure(i, weight=1, uniform="kpi")
            self.tarjetas[ficha["clave"]] = t

        self.cuaderno = ttk.Notebook(self)
        self.cuaderno.pack(fill="both", expand=True, pady=(8, 0))
        self._pestana_graficos()
        self._pestana_ficha()
        self._pestana_datos()

    # ------------------------------------------------------------- filtros
    def _barra_filtros(self, abrir_ventana):
        barra = ttk.Frame(self)
        barra.pack(fill="x")
        ttk.Label(barra, text="Período").pack(side="left")
        self.var_periodo = tk.StringVar(value=PERIODOS[0][1])
        combo = ttk.Combobox(barra, textvariable=self.var_periodo, state="readonly", width=17,
                             values=[n for _, n in PERIODOS])
        combo.pack(side="left", padx=(4, 6))
        combo.bind("<<ComboboxSelected>>", lambda e: self._elegir_periodo())

        # desde / hasta: solo se muestran con el período 'Personalizado'
        self.fechas = ttk.Frame(barra)
        self.var_desde = tk.StringVar()
        self.var_hasta = tk.StringVar()
        e1 = ttk.Entry(self.fechas, textvariable=self.var_desde, width=11)
        e1.pack(side="left")
        ttk.Label(self.fechas, text="a").pack(side="left", padx=4)
        e2 = ttk.Entry(self.fechas, textvariable=self.var_hasta, width=11)
        e2.pack(side="left")
        for e in (e1, e2):
            e.bind("<Return>", lambda ev: self.aplicar_fechas())
        ttk.Button(self.fechas, text="Aplicar", command=self.aplicar_fechas).pack(side="left", padx=(4, 0))
        self.ancla_fechas = ttk.Frame(barra)          # marca la posición de las fechas en la barra
        self.ancla_fechas.pack(side="left", padx=(0, 10))

        ttk.Label(barra, text="Producto").pack(side="left")
        self.var_producto = tk.StringVar(value=PRODUCTOS[0][1])
        c2 = ttk.Combobox(barra, textvariable=self.var_producto, state="readonly", width=10,
                          values=[n for _, n in PRODUCTOS])
        c2.pack(side="left", padx=(4, 10))
        c2.bind("<<ComboboxSelected>>", lambda e: self.refrescar())

        if abrir_ventana:
            ttk.Button(barra, text="Ventana aparte", command=abrir_ventana).pack(side="right")
        ttk.Button(barra, text="Exportar PNG", command=self.exportar).pack(side="right", padx=6)

    def _elegir_periodo(self):
        if self._clave_periodo() == "personalizado":
            if self.personalizado is None:
                self.personalizado = self._rango_actual_o_mes()
            self.fechas.pack(in_=self.ancla_fechas, side="left")
        else:
            self.fechas.pack_forget()
        self.refrescar()

    def _clave_periodo(self):
        nombre = self.var_periodo.get()
        return next(c for c, n in PERIODOS if n == nombre)

    def _rango_actual_o_mes(self):
        if self.resultado:
            return self.resultado["desde"], self.resultado["hasta"]
        return self.s.indicadores.rango("mes")

    def aplicar_fechas(self):
        def accion():
            desde = self.app.fecha(self.var_desde.get())
            hasta = self.app.fecha(self.var_hasta.get())
            if desde > hasta:
                raise ValueError("La fecha 'desde' debe ser anterior o igual a 'hasta'.")
            if (hasta - desde).days > 366:
                raise ValueError("El período puede abarcar a lo más un año.")
            self.personalizado = (desde, hasta)
            self.var_periodo.set(dict(PERIODOS)["personalizado"])
        self.app.ejecutar(accion)

    def filtros(self):
        clave = self._clave_periodo()
        if clave == "personalizado":
            desde, hasta = self.personalizado or self.s.indicadores.rango("mes")
        else:
            desde, hasta = self.s.indicadores.rango(clave)
        producto = next(c for c, n in PRODUCTOS if n == self.var_producto.get())
        return desde, hasta, producto

    # ---------------------------------------------------------- actualizar
    def olvidar_cambios(self):
        """Tras reiniciar la demo no se comparan valores con los de antes."""
        self.filtros_previos = self.valores_ultimos = self.valores_anteriores = None

    def refrescar(self):
        desde, hasta, producto = self.filtros()
        r = self.s.indicadores.calcular(desde, hasta, producto)
        clave = (id(r), self.s.version)
        if clave == self.clave_dibujada:
            return                                    # nada cambió desde el último dibujo
        self.clave_dibujada = clave
        self.resultado = r
        self.var_desde.set(desde.strftime("%d-%m-%Y"))
        self.var_hasta.set(hasta.strftime("%d-%m-%Y"))

        # Δ: cambio de cada KPI respecto del cálculo anterior con los mismos filtros
        filtros = (desde, hasta, producto)
        valores = {c: k["valor"] for c, k in r["kpis"].items()}
        if filtros != self.filtros_previos:
            self.filtros_previos, self.valores_anteriores = filtros, None
        elif valores != self.valores_ultimos:
            self.valores_anteriores = self.valores_ultimos
        self.valores_ultimos = valores

        self._mostrar_resumen(r)
        for c, t in self.tarjetas.items():
            anterior = self.valores_anteriores.get(c) if self.valores_anteriores else None
            t.mostrar(r["kpis"][c], anterior)
        self._dibujar(r)
        self._llenar_ficha(r)
        self._llenar_datos(r)

    def _mostrar_resumen(self, r):
        operados = sum(1 for d in r["dias"] if d["oferta_h"] > 0 and not d["futuro"])
        periodo = f"{r['desde']:%d-%m-%Y} a {r['hasta']:%d-%m-%Y}"
        if r["desde"] > r["hoy"]:
            detalle = "aún no empieza: los gráficos muestran lo ya reservado"
        elif r["hasta"] > r["hoy"]:
            detalle = f"KPI hasta hoy ({dias_texto(operados, 'operado')})"
        else:
            detalle = dias_texto(operados, "operado")
        self.resumen.set(f"{periodo} · {detalle}")
        if r["reservas"] == 0:
            h_desde, h_hasta = self.s.indicadores.rango_historial()
            self.aviso.set(f"Sin reservas en este período (el historial va del {h_desde:%d-%m} "
                           f"al {h_hasta:%d-%m-%Y})")
        else:
            self.aviso.set("")

    # ============================================================ gráficos
    def _pestana_graficos(self):
        marco = ttk.Frame(self.cuaderno, padding=4)
        self.cuaderno.add(marco, text=" Gráficos ")
        self.figura = Figure(figsize=(11, 5.2), dpi=96, layout="constrained", facecolor="white")
        self.ax_ingreso = self.figura.add_subplot(2, 2, 1)
        self.ax_util = self.figura.add_subplot(2, 2, 2)
        self.ax_perfil = self.figura.add_subplot(2, 2, 3)
        self.ax_cont = self.figura.add_subplot(2, 2, 4)
        self.lienzo = FigureCanvasTkAgg(self.figura, master=marco)
        self.lienzo.get_tk_widget().pack(fill="both", expand=True)
        self.lienzo.mpl_connect("motion_notify_event", self._mover)
        self.lienzo.mpl_connect("axes_leave_event", lambda e: self.info.set(""))

    @staticmethod
    def _estilo(ax, titulo):
        ax.clear()
        ax.set_title(titulo, pad=6)
        for lado in ("top", "right"):
            ax.spines[lado].set_visible(False)
        ax.spines["left"].set_color(EJE)
        ax.spines["bottom"].set_color(EJE)
        ax.grid(axis="y", color=GRILLA, linewidth=0.8, linestyle="-")
        ax.set_axisbelow(True)
        ax.tick_params(length=0)

    @staticmethod
    def _vacio(ax, texto="Sin datos en el período"):
        ax.text(0.5, 0.5, texto, ha="center", va="center",
                color=TINTA_2, transform=ax.transAxes)
        ax.set_xticks([])
        ax.set_yticks([])

    def _eje_dias(self, ax, dias):
        n = len(dias)
        paso = max(1, math.ceil(n / 12))
        posiciones = list(range(0, n, paso))
        ax.set_xticks(posiciones)
        ax.set_xticklabels([dias[i]["fecha"].strftime("%d-%m") for i in posiciones])
        ax.set_xlim(-0.6, n - 0.4)
        futuros = [i for i, d in enumerate(dias) if d["futuro"]]
        if futuros and futuros[0] > 0:
            x = futuros[0] - 0.5
            ax.axvline(x, color=TINTA_2, linewidth=0.8)
            ax.text(x + 0.15, 1.0, "próximos días", transform=ax.get_xaxis_transform(),
                    va="top", ha="left", fontsize=7.5, color=TINTA_2)

    def _dibujar(self, r):
        dias = r["dias"]
        self._grafico_ingreso(r, dias)
        self._grafico_utilizacion(r, dias)
        self._grafico_perfil(r)
        self._grafico_contingencias(r)
        self.lienzo.draw_idle()

    def _grafico_ingreso(self, r, dias):
        ax = self.ax_ingreso
        self._estilo(ax, "Ingreso diario")
        if not any(d["ingreso_A"] or d["ingreso_B"] for d in dias):
            return self._vacio(ax, "Sin ingresos en el período")
        x = range(len(dias))
        a = [d["ingreso_A"] for d in dias]
        b = [d["ingreso_B"] for d in dias]
        alfa = [0.45 if d["futuro"] else 1 for d in dias]
        series = []
        if r["producto"] in (None, "A"):
            series.append(("Abono", a, AZUL, [0] * len(dias)))
        if r["producto"] in (None, "B"):
            base = a if r["producto"] is None else [0] * len(dias)
            series.append(("Por horas", b, NARANJA, base))
        for nombre, valores, color, base in series:
            barras = ax.bar(x, valores, bottom=base, width=0.72, color=color, label=nombre,
                            edgecolor="white", linewidth=1)
            for barra, al in zip(barras, alfa):
                barra.set_alpha(al)
        ax.yaxis.set_major_formatter(FuncFormatter(pesos_eje))
        self._eje_dias(ax, dias)
        if len(series) > 1:
            ax.legend(loc="upper right", ncols=2)            # a la izquierda choca con "hoy"
            ax.set_ylim(top=ax.get_ylim()[1] * 1.15)       # espacio para la leyenda

    def _grafico_utilizacion(self, r, dias):
        ax = self.ax_util
        self._estilo(ax, "Utilización diaria")
        puntos = [(i, d["utilizacion"]) for i, d in enumerate(dias) if d["utilizacion"] is not None]
        if not puntos or not any(u for _, u in puntos):
            return self._vacio(ax, "Sin horas vendidas en el período")
        xs, ys = zip(*puntos)
        # toda la serie en tono claro; encima, en tono pleno, los días ya transcurridos
        ax.plot(xs, ys, color=AZUL, alpha=0.45, linewidth=2, marker="o", markersize=4.5,
                markeredgecolor="white", markeredgewidth=1)
        pasados = [(i, u) for i, u in puntos if not dias[i]["futuro"]]
        if pasados:
            px, py = zip(*pasados)
            ax.plot(px, py, color=AZUL, linewidth=2, marker="o", markersize=4.5,
                    markeredgecolor="white", markeredgewidth=1)
        promedio = r["kpis"]["utilizacion"]["valor"]
        if promedio is not None:
            ax.axhline(promedio, color=NEUTRO, linewidth=1)
            ax.text(0.995, promedio - 1.5, f"período {dec(promedio, 1)} %",
                    transform=ax.get_yaxis_transform(), ha="right", va="top", fontsize=7.5,
                    color=TINTA_2)
        ax.set_ylim(0, max(100, max(ys) * 1.08))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: f"{v:.0f} %"))
        self._eje_dias(ax, dias)

    def _grafico_perfil(self, r):
        ax = self.ax_perfil
        self._estilo(ax, "Espacios por hora (promedio diario)")
        if not r["dias"]:
            return self._vacio(ax)
        perfil = r["perfil"]
        x = range(len(perfil))
        cap = [p["capacidad"] for p in perfil]
        ven = [p["vendida"] for p in perfil]
        ax.plot(x, cap, color=NEUTRO, linewidth=2, label="Ofrecidos")
        ax.plot(x, ven, color=AZUL, linewidth=2, label="Vendidos")
        ax.fill_between(x, ven, cap, where=[c >= v for c, v in zip(cap, ven)], color=AZUL,
                        alpha=0.08, linewidth=0)
        posiciones = [i for i, p in enumerate(perfil) if p["bloque"] % 4 == 0]
        ax.set_xticks(posiciones)
        ax.set_xticklabels([bloque_a_hora(perfil[i]["bloque"]) for i in posiciones])
        ax.set_xlim(-0.5, len(perfil) - 0.5)
        ax.set_ylim(bottom=0)
        ax.legend(loc="upper right")

    def _grafico_contingencias(self, r):
        ax = self.ax_cont
        total = sum(n for _, n in r["contingencias"])
        self._estilo(ax, f"Contingencias ({total})")
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", color=GRILLA, linewidth=0.8, linestyle="-")
        nombres = [n for n, _ in r["contingencias"]][::-1]
        valores = [v for _, v in r["contingencias"]][::-1]
        ax.barh(range(len(nombres)), valores, height=0.6, color=AZUL)
        ax.set_yticks(range(len(nombres)))
        ax.set_yticklabels(nombres)
        tope = max(valores) if valores and max(valores) > 0 else 1
        ax.set_xlim(0, tope * 1.15)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        for i, v in enumerate(valores):
            ax.text(v + tope * 0.01, i, str(v), va="center", fontsize=8, color=TINTA)
        ax.spines["left"].set_visible(False)

    # --------------------------------------------------------------- hover
    def _mover(self, evento):
        r = self.resultado
        if r is None or evento.inaxes is None or evento.xdata is None:
            return
        ax, dias = evento.inaxes, r["dias"]
        if ax in (self.ax_ingreso, self.ax_util) and dias:
            i = int(round(evento.xdata))
            if 0 <= i < len(dias):
                d = dias[i]
                futuro = " (próximo)" if d["futuro"] else ""
                util = "—" if d["utilizacion"] is None else f"{dec(d['utilizacion'], 1)} %"
                self.info.set(
                    f"{mostrar_fecha(d['fecha'])}{futuro} · abono {pesos(d['ingreso_A'])} · "
                    f"por horas {pesos(d['ingreso_B'])} · utilización {util} · "
                    f"{d['reservas']} reservas · {d['contingencias']} contingencias")
        elif ax is self.ax_perfil and r["dias"]:
            i = int(round(evento.xdata))
            if 0 <= i < len(r["perfil"]):
                p = r["perfil"][i]
                libre = p["capacidad"] - p["vendida"]
                self.info.set(f"{texto_rango(p['bloque'], p['bloque'] + 1)} · ofrecidos "
                              f"{dec(p['capacidad'], 1)} · vendidos {dec(p['vendida'], 1)} · "
                              f"sin vender {dec(libre, 1)}")
        elif ax is self.ax_cont and evento.ydata is not None:
            nombres = [n for n, _ in r["contingencias"]][::-1]
            valores = [v for _, v in r["contingencias"]][::-1]
            i = int(round(evento.ydata))
            if 0 <= i < len(nombres):
                dias_op = r["kpis"]["contingencias"]["denominador"]
                frecuencia = f" · {dec(valores[i] / dias_op, 2)} por día" if dias_op else ""
                self.info.set(f"{nombres[i]}: {valores[i]}{frecuencia}")

    # ============================================================== ficha
    def _pestana_ficha(self):
        marco = ttk.Frame(self.cuaderno, padding=6)
        self.cuaderno.add(marco, text=" Ficha de indicadores ")
        izq = ttk.Frame(marco)
        izq.pack(side="left", fill="y")
        columnas = ["Indicador", "Valor", "Cálculo"]
        anchos = {"Indicador": 230, "Valor": 110, "Cálculo": 230}
        self.arbol_ficha = self._arbol(izq, columnas, anchos, alto=6)
        self.arbol_ficha.bind("<<TreeviewSelect>>", lambda e: self._detalle_ficha())
        # detalle del indicador elegido: una fila por concepto, etiqueta en negrita
        der = ttk.Frame(marco, padding=(16, 0, 0, 0))
        der.pack(side="left", fill="both", expand=True)
        self.detalle = {}
        for i, concepto in enumerate(["Definición", "Fórmula", "Unidad", "Fuente", "Período", "Para decidir"]):
            ttk.Label(der, text=concepto, style="Sub2.TLabel").grid(row=i, column=0, sticky="nw", pady=3)
            var = tk.StringVar()
            etiqueta = ttk.Label(der, textvariable=var, justify="left", wraplength=640)
            etiqueta.grid(row=i, column=1, sticky="nw", padx=(10, 0), pady=3)
            self.detalle[concepto] = var
        der.columnconfigure(1, weight=1)

    @staticmethod
    def _arbol(padre, columnas, anchos, alto):
        marco = ttk.Frame(padre)
        marco.pack(fill="both", expand=True)
        arbol = ttk.Treeview(marco, columns=columnas, show="headings", height=alto, selectmode="browse")
        for c in columnas:
            arbol.heading(c, text=c, anchor="w")
            arbol.column(c, width=anchos.get(c, 90), anchor="w", stretch=True)
        sy = ttk.Scrollbar(marco, orient="vertical", command=arbol.yview)
        sx = ttk.Scrollbar(marco, orient="horizontal", command=arbol.xview)
        arbol.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        arbol.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        marco.rowconfigure(0, weight=1)
        marco.columnconfigure(0, weight=1)
        return arbol

    def _llenar_ficha(self, r):
        elegido = self.arbol_ficha.selection()
        self.arbol_ficha.delete(*self.arbol_ficha.get_children())
        for f in FICHA:
            k = r["kpis"][f["clave"]]
            num, den = k["numerador"], k["denominador"]
            if f["clave"] == "ingresos":
                calculo = f"+ {pesos(k['reservado'])} reservado después" if k["reservado"] else "cobrado"
            elif not k.get("aplica", True):
                calculo = "no aplica al abono"
            else:
                calculo = f"{dec(num, 1) if num % 1 else miles(num)} / {dec(den, 1) if den % 1 else miles(den)}"
            self.arbol_ficha.insert("", "end", iid=f["clave"], values=[
                f["nombre"], texto_kpi(f["clave"], k["valor"]), calculo])
        self.arbol_ficha.selection_set(elegido[0] if elegido else FICHA[0]["clave"])

    def _detalle_ficha(self):
        sel = self.arbol_ficha.selection()
        if not sel:
            return
        f = FICHA_POR_CLAVE[sel[0]]
        periodo = ("Días con fecha de servicio desde el inicio del período hasta hoy (según el reloj). "
                   "Los días siguientes aún no tienen cancelaciones, rechazos ni contingencias: "
                   "solo aparecen en los gráficos, en tono claro.")
        if f["clave"] in ("cancelacion", "rechazo"):
            periodo += " Solo reservas por horas."
        if f["clave"] == "contingencias":
            periodo += " Con filtro de producto no se cuentan los regresos del dueño."
        if f["clave"] == "utilizacion":
            periodo += " El filtro de producto solo cambia las horas vendidas."
        for concepto, texto in [("Definición", f["definicion"]), ("Fórmula", f["formula"]),
                                ("Unidad", f["unidad"]), ("Fuente", f["fuente"]), ("Período", periodo),
                                ("Para decidir", f["decision"])]:
            self.detalle[concepto].set(texto)

    # ========================================================= datos por día
    def _pestana_datos(self):
        marco = ttk.Frame(self.cuaderno, padding=6)
        self.cuaderno.add(marco, text=" Datos por día ")
        columnas = ["Fecha", "Estado", "Ofrecidas (h)", "Vendidas (h)", "Utilización", "Ingreso abono",
                    "Ingreso por horas", "Reservas", "Canceladas", "Contingencias", "Rechazos"]
        anchos = {"Fecha": 120, "Estado": 70}
        self.arbol_datos = self._arbol(marco, columnas, anchos, alto=12)

    def _llenar_datos(self, r):
        self.arbol_datos.delete(*self.arbol_datos.get_children())
        for d in r["dias"]:
            util = "—" if d["utilizacion"] is None else f"{dec(d['utilizacion'], 1)} %"
            self.arbol_datos.insert("", "end", values=[
                mostrar_fecha(d["fecha"]), "próximo" if d["futuro"] else "",
                dec(d["oferta_h"], 1), dec(d["vendida_h"], 1), util, pesos(d["ingreso_A"]),
                pesos(d["ingreso_B"]), d["reservas"], d["canceladas"], d["contingencias"],
                d["rechazos"]])

    # ============================================================ exportar
    def exportar(self):
        if self.resultado is None:
            return
        r = self.resultado
        nombre = f"dashboard_{r['desde']:%Y%m%d}_{r['hasta']:%Y%m%d}.png"
        ruta = filedialog.asksaveasfilename(
            parent=self, title="Exportar gráficos del dashboard", defaultextension=".png",
            initialdir=CARPETA_FIGURAS if os.path.isdir(CARPETA_FIGURAS) else BASE,
            initialfile=nombre, filetypes=[("Imagen PNG", "*.png")])
        if ruta:
            self.figura.savefig(ruta, dpi=150, facecolor="white")
            self.info.set(f"Gráficos exportados a {ruta}")

