"""Interfaz gráfica (Tkinter) del prototipo.

Uso:
    python interfaz.py               abre la interfaz (en modo demo, donde quedó la demo)
    python interfaz.py --reiniciar   abre la demo desde su punto de partida

Igual que la consola, la interfaz solo pide datos y muestra resultados: toda
regla de negocio vive en el paquete `sistema`. Si una operación no es válida,
el servicio lanza ErrorNegocio y aquí solo se muestra el motivo en un aviso.
Se usa únicamente tkinter, que viene incluido en Python (librería estándar).
"""
import os
import sys
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import messagebox, ttk

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import comun                                                    # noqa: E402
from comun import caja, icono_ayuda                             # noqa: E402
from consola import LETRAS, pesos                               # noqa: E402
from dashboard import PanelDashboard                            # noqa: E402
from sistema import ErrorNegocio, Sistema                       # noqa: E402
from sistema import config, demo                                # noqa: E402
from sistema.modelo import Estado                               # noqa: E402
from sistema.tiempo import (DIAS_CORTOS, VENTANA_FIN, VENTANA_INICIO,  # noqa: E402
                            bloque_a_hora, bloque_de, hora_a_bloque, leer_fecha,
                            leer_momento, mostrar_fecha, mostrar_momento, texto_rango)

CARPETA_DATOS = os.path.join(BASE, "datos")
BLOQUES = range(VENTANA_INICIO, VENTANA_FIN)
FUENTE = ("Segoe UI", 10)

COLORES = {
    "nocedido": "#e4e4e7",     # el propietario no cedió ese bloque
    "libre": "#bbf7d0",        # cedido y sin vehículo
    "bloqueado": "#fca5a5",    # el propietario lo recuperó
    "vacio": "#f4f4f5",
    "num": "#f8fafc",
    "colchon": "#fef08a",      # margen menor que el colchón BETA
    "desborde": "#fecaca",     # más reservas que espacios
}
MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre",
         "Octubre", "Noviembre", "Diciembre"]
# un color por reserva dentro de la grilla
PALETA = ["#2563eb", "#7c3aed", "#db2777", "#ea580c", "#0d9488", "#4f46e5",
          "#b45309", "#0891b2", "#9333ea", "#be123c", "#15803d", "#475569"]


class FaltaSeleccion(Exception):
    """El usuario apretó un botón sin elegir antes una fila de la tabla."""


# ======================================================================
#  Componentes reutilizables
# ======================================================================
class Tabla(ttk.Frame):
    """Treeview con barra de desplazamiento y selección de una fila."""

    def __init__(self, padre, columnas, alto=8, anchos=None):
        super().__init__(padre)
        anchos = anchos or {}
        self.arbol = ttk.Treeview(self, columns=columnas, show="headings", height=alto,
                                  selectmode="browse")
        for col in columnas:
            self.arbol.heading(col, text=col, anchor="w")
            self.arbol.column(col, width=anchos.get(col, 90), anchor="w", stretch=True)
        barra = ttk.Scrollbar(self, orient="vertical", command=self.arbol.yview)
        self.arbol.configure(yscrollcommand=barra.set)
        self.arbol.grid(row=0, column=0, sticky="nsew")
        barra.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.arbol.tag_configure("alerta", background="#fecaca")
        self.arbol.tag_configure("aviso", background="#fef9c3")

    def cargar(self, filas, ids=None, etiquetas=None):
        """Reemplaza el contenido. Si la fila elegida sigue existiendo, la mantiene."""
        anterior = self.seleccion()
        self.arbol.delete(*self.arbol.get_children())
        for k, fila in enumerate(filas):
            tags = (etiquetas[k],) if etiquetas and etiquetas[k] else ()
            self.arbol.insert("", "end", iid=ids[k] if ids else None,
                              values=[str(v) for v in fila], tags=tags)
        if anterior and self.arbol.exists(anterior):
            self.arbol.selection_set(anterior)
            self.arbol.see(anterior)

    def seleccion(self):
        elegidas = self.arbol.selection()
        return elegidas[0] if elegidas else None

    def elegir(self, iid):
        if iid and self.arbol.exists(iid):
            self.arbol.selection_set(iid)
            self.arbol.see(iid)

    def al_elegir(self, funcion):
        self.arbol.bind("<<TreeviewSelect>>", lambda e: funcion())


class Formulario(ttk.Frame):
    """Campos de texto con etiqueta y valor por defecto."""

    def __init__(self, padre, campos, ancho=14):
        super().__init__(padre)
        self.vars = {}
        for i, (clave, etiqueta, defecto) in enumerate(campos):
            ttk.Label(self, text=etiqueta).grid(row=i, column=0, sticky="w", padx=(0, 6), pady=2)
            var = tk.StringVar(value=defecto)
            ttk.Entry(self, textvariable=var, width=ancho).grid(row=i, column=1, sticky="ew", pady=2)
            self.vars[clave] = var
        self.columnconfigure(1, weight=1)

    def __getitem__(self, clave):
        return self.vars[clave].get().strip()

    def poner(self, clave, valor):
        self.vars[clave].set(valor)


class Grilla(ttk.Frame):
    """Matriz filas x bloques de 30 min dibujada en un Canvas.

    Cada celda es una tupla (tipo, valor, detalle):
      tipo     -> color de fondo (ver COLORES); 'ocupado' usa un color por reserva
      valor    -> id de la reserva (si está ocupada) o el número a escribir
      detalle  -> texto que aparece al pasar el mouse por encima
    """
    ANCHO_ETIQUETA = 150
    ANCHO_CELDA = 26
    ALTO_FILA = 22
    ALTO_CABECERA = 22

    LEYENDA = [("No cedido", COLORES["nocedido"]), ("Libre", COLORES["libre"]),
               ("Recuperado por el dueño", COLORES["bloqueado"]), ("Con vehículo", PALETA[0])]

    def __init__(self, padre, alto=260, leyenda_extra=()):
        super().__init__(padre)
        self.canvas = tk.Canvas(self, bg="white", height=alto, highlightthickness=0)
        sy = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        sx = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        leyenda = ttk.Frame(self)
        leyenda.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        for texto, color in self.LEYENDA + list(leyenda_extra):
            tk.Label(leyenda, bg=color, width=2, relief="solid", bd=1).pack(side="left", padx=(0, 4))
            ttk.Label(leyenda, text=texto).pack(side="left", padx=(0, 14))
        # detalle de la celda bajo el mouse (vacío hasta que se pasa por encima)
        self.info = tk.StringVar()
        ttk.Label(leyenda, textvariable=self.info, style="Info.TLabel").pack(side="left", padx=(16, 0))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.detalles = []
        self.canvas.bind("<Motion>", self._mover)
        self.canvas.bind("<Leave>", lambda e: self.info.set(""))

    def dibujar(self, filas):
        c = self.canvas
        c.delete("all")
        W, H = self.ANCHO_CELDA, self.ALTO_FILA
        x0, y0 = self.ANCHO_ETIQUETA, self.ALTO_CABECERA
        codigos = {}                                   # reserva -> índice de letra y color
        self.detalles = []
        for j, b in enumerate(BLOQUES):
            if b % 2 == 0:
                c.create_text(x0 + j * W + 3, y0 / 2, text=f"{b // 2:02d}", anchor="w",
                              font=("Segoe UI", 8), fill="#555")
        for i, (etiqueta, celdas) in enumerate(filas):
            y = y0 + i * H
            c.create_text(6, y + H / 2, text=etiqueta, anchor="w", font=("Segoe UI", 9))
            fila_detalle = []
            for j, (tipo, valor, detalle) in enumerate(celdas):
                x = x0 + j * W
                texto, fondo, tinta = "", COLORES.get(tipo, "white"), "#111"
                if tipo == "ocupado":
                    k = codigos.setdefault(valor, len(codigos))
                    fondo, texto, tinta = PALETA[k % len(PALETA)], LETRAS[k % len(LETRAS)], "white"
                elif tipo == "bloqueado":
                    texto, tinta = "X", "#7f1d1d"
                elif tipo in ("num", "colchon", "desborde"):
                    texto = valor
                c.create_rectangle(x, y, x + W, y + H, fill=fondo, outline="white")
                if texto:
                    c.create_text(x + W / 2, y + H / 2, text=texto, fill=tinta,
                                  font=("Segoe UI", 8, "bold"))
                fila_detalle.append(detalle)
            self.detalles.append(fila_detalle)
        for j, b in enumerate(BLOQUES):                 # línea suave en cada hora
            if b % 2 == 0:
                c.create_line(x0 + j * W, y0, x0 + j * W, y0 + len(filas) * H, fill="#d4d4d8")
        c.configure(scrollregion=(0, 0, x0 + len(BLOQUES) * W + 4, y0 + len(filas) * H + 4))

    def _mover(self, evento):
        x, y = self.canvas.canvasx(evento.x), self.canvas.canvasy(evento.y)
        j = int((x - self.ANCHO_ETIQUETA) // self.ANCHO_CELDA)
        i = int((y - self.ALTO_CABECERA) // self.ALTO_FILA)
        if x >= self.ANCHO_ETIQUETA and y >= self.ALTO_CABECERA and 0 <= i < len(self.detalles) \
                and 0 <= j < len(self.detalles[i]):
            self.info.set(self.detalles[i][j])


# ----------------------------------------------- filas de reserva en tablas
# Cada vista elige solo las columnas que le sirven (el cliente no necesita ver
# su propio id ni el espacio físico; el valet necesita la patente).
def recorrido(s, r):
    """Espacios por los que pasa la reserva, sin repetir: 'E27 › E50'."""
    espacios = []
    for g in s.pool.segmentos_de(r):
        if g.espacio_id not in espacios:
            espacios.append(g.espacio_id)
    if not espacios:
        return "sin asignar"
    texto = " › ".join(espacios)
    if r.esta_activa() and s.pool.rangos_sin_asignar(r):
        texto += " (parcial)"
    return texto


CELDAS_RESERVA = {
    "Reserva": lambda s, r: r.id,
    "Patente": lambda s, r: r.patente,
    "Tipo": lambda s, r: comun.producto(r.producto),
    "Fecha": lambda s, r: mostrar_fecha(r.dia()),
    "Horario": lambda s, r: texto_rango(r.inicio, r.fin),
    "Estado": lambda s, r: comun.estado(r.estado),
    "Valor": lambda s, r: pesos(r.valor_cobrado),
    "Espacio": recorrido,
}
ANCHOS_RESERVA = {"Reserva": 70, "Patente": 80, "Tipo": 80, "Fecha": 110, "Horario": 100,
                  "Estado": 90, "Valor": 85, "Espacio": 160, "Falta asignar": 150}


def falta_asignar(r, rangos):
    """Tramos sin espacio de una reserva pendiente; 'Todo el horario' si no tiene ninguno."""
    if len(rangos) == 1 and tuple(rangos[0]) == (r.inicio, r.fin):
        return "Todo el horario"
    return ", ".join(texto_rango(a, b) for a, b in rangos)


def horas(x):
    """101.5 -> '101,5 h'."""
    return f"{x:g} h".replace(".", ",")


def fila_reserva(s, r, columnas):
    return [CELDAS_RESERVA[c](s, r) for c in columnas]


class Pestana(ttk.Frame):
    """Base de cada pestaña: conoce la aplicación y sabe refrescarse."""

    def __init__(self, padre, app, padding=10):
        super().__init__(padre, padding=padding)
        self.app = app
        self.s = app.s

    def refrescar(self):
        pass


class VistaConFecha(Pestana):
    """Pestaña con una barra para elegir el día que se muestra."""

    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.dia = None                                 # None = hoy según el reloj del sistema
        barra = ttk.Frame(self)
        barra.pack(fill="x", pady=(0, 8))
        ttk.Label(barra, text="Fecha").pack(side="left")
        self.var_fecha = tk.StringVar()
        entrada = ttk.Entry(barra, textvariable=self.var_fecha, width=14)
        entrada.pack(side="left", padx=6)
        entrada.bind("<Return>", lambda e: self.ir())
        ttk.Button(barra, text="Ver", command=self.ir).pack(side="left")
        ttk.Button(barra, text="◀", width=3, command=lambda: self.mover(-1)).pack(side="left", padx=(14, 2))
        ttk.Button(barra, text="Hoy", command=lambda: self.mover(None)).pack(side="left")
        ttk.Button(barra, text="▶", width=3, command=lambda: self.mover(1)).pack(side="left", padx=2)
        self.barra = barra

    def fecha(self):
        return self.dia or self.s.hoy()

    def ir(self):
        def accion():
            self.dia = self.app.fecha(self.var_fecha.get())
        self.app.ejecutar(accion)

    def mover(self, dias):
        self.dia = None if dias is None else self.fecha() + timedelta(days=dias)
        self.app.refrescar()

    def refrescar(self):
        self.var_fecha.set(self.fecha().strftime("%d-%m-%Y"))
        self.mostrar(self.fecha())

    def mostrar(self, fecha):
        pass


# ======================================================================
#  Propietario
# ======================================================================
class PestanaPropietario(Pestana):
    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.pid = None

        izq = ttk.Frame(self)
        izq.pack(side="left", fill="y", padx=(0, 12))
        ttk.Label(izq, text="Propietarios", style="Seccion.TLabel").pack(anchor="w", pady=(0, 4))
        self.tabla = Tabla(izq, ["Nombre", "Espacio", "Ahora"], alto=24,
                           anchos={"Nombre": 150, "Espacio": 65, "Ahora": 130})
        self.tabla.pack(fill="y", expand=True)
        self.tabla.al_elegir(self.elegir)

        der = ttk.Frame(self)
        der.pack(side="left", fill="both", expand=True)
        self.encabezado = tk.StringVar(value="Elija un propietario.")
        ttk.Label(der, textvariable=self.encabezado, style="Seccion.TLabel").pack(anchor="w")
        self.estado = tk.StringVar()
        ttk.Label(der, textvariable=self.estado, style="Nota.TLabel").pack(anchor="w")
        ttk.Label(der, text="Próximos 7 días", style="Sub2.TLabel").pack(anchor="w", pady=(8, 2))
        self.grilla = Grilla(der, alto=7 * Grilla.ALTO_FILA + Grilla.ALTO_CABECERA + 4)
        self.grilla.pack(fill="x")

        medio = ttk.Frame(der)
        medio.pack(fill="x", pady=8)
        marco = caja(medio, "Plantilla vigente", padding=6)
        marco.pack(side="left", fill="both", expand=True)
        self.plantilla = Tabla(marco, ["Día", "Horario", "Vigencia"], alto=4,
                               anchos={"Día": 60, "Horario": 110, "Vigencia": 220})
        self.plantilla.pack(fill="both", expand=True)
        marco = caja(medio, "Este mes", ayuda=f"Se paga {pesos(config.PAGO_PROPIETARIO_HORA)} por cada "
                     "hora cedida al pool, aunque ningún vehículo la use.")
        marco.pack(side="left", fill="both", padx=(10, 0))
        self.resumen = tk.StringVar()
        ttk.Label(marco, textvariable=self.resumen, justify="left").pack(anchor="w")

        acciones = ttk.Frame(der)
        acciones.pack(fill="x")
        for i in range(3):
            acciones.columnconfigure(i, weight=1)

        marco = caja(acciones, "Liberar espacio", ayuda="Cede el espacio en un período adicional a la "
                     "plantilla. Cada hora cedida se paga, se use o no.")
        marco.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.f_liberar = Formulario(marco, [("fecha", "Fecha", "hoy"), ("desde", "Desde", "ahora"),
                                            ("hasta", "Hasta", "18:00")])
        self.f_liberar.pack(fill="x")
        ttk.Button(marco, text="Liberar", command=self.liberar).pack(anchor="e", pady=(6, 0))

        marco = caja(acciones, "Recuperar espacio", ayuda="El dueño siempre tiene prioridad: si hay un "
                     "vehículo, el sistema lo traslada. Avisar con "
                     f"{config.AVISO_REGRESO_MIN} min o más permite moverlo antes de que llegue.")
        marco.grid(row=0, column=1, sticky="nsew", padx=(0, 8))
        self.f_bloquear = Formulario(marco, [("fecha", "Fecha", "hoy"), ("desde", "Desde", "ahora"),
                                             ("hasta", "Hasta", bloque_a_hora(VENTANA_FIN)),
                                             ("motivo", "Motivo", "Uso del propietario")])
        self.f_bloquear.pack(fill="x")
        ttk.Button(marco, text="Recuperar", command=self.bloquear).pack(anchor="e", pady=(6, 0))

        marco = caja(acciones, "Plantilla semanal", ayuda="Horario habitual en que el dueño deja el "
                     "espacio libre. Reemplaza la semana completa. Sin fecha 'hasta', rige 90 días.")
        marco.grid(row=0, column=2, sticky="nsew")
        dias = ttk.Frame(marco)
        dias.pack(anchor="w", pady=(0, 4))
        self.dias = []
        for i, letra in enumerate("LMXJVSD"):
            var = tk.BooleanVar(value=i < 5)
            ttk.Checkbutton(dias, text=letra, variable=var).pack(side="left")
            self.dias.append(var)
        self.f_plantilla = Formulario(marco, [("sale", "Sale a las", "08:30"), ("vuelve", "Vuelve a las", "18:00"),
                                              ("desde", "Desde", "mañana"), ("hasta", "Hasta", "")])
        self.f_plantilla.pack(fill="x")
        ttk.Button(marco, text="Guardar plantilla", command=self.definir_plantilla).pack(anchor="e", pady=(6, 0))

    # ------------------------------------------------------------------
    def refrescar(self):
        ahora = self.s.ahora()
        props = self.s.repo.propietarios
        self.tabla.cargar([[p.nombre, p.espacio_id,
                            comun.estado_espacio(self.s.pool.estado_espacio(p.espacio_id, ahora))]
                           for p in props], ids=[p.id for p in props])
        if self.pid and not self.tabla.arbol.exists(self.pid):
            self.pid = None
        self.mostrar()

    def elegir(self):
        self.pid = self.tabla.seleccion()
        self.mostrar()

    def propietario(self):
        if not self.pid:
            raise FaltaSeleccion("Seleccione primero un propietario de la lista.")
        return self.s.buscar_propietario(self.pid)

    def mostrar(self):
        if not self.pid:
            return
        prop = self.s.buscar_propietario(self.pid)
        hoy = self.s.hoy()
        self.encabezado.set(f"{prop.nombre} · espacio {prop.espacio_id}")
        self.estado.set("Ahora: " + comun.estado_espacio(
            self.s.pool.estado_espacio(prop.espacio_id, self.s.ahora())))
        filas = []
        for k in range(7):
            dia = hoy + timedelta(days=k)
            filas.append((mostrar_fecha(dia), [self.app.celda(prop.espacio_id, dia, b) for b in BLOQUES]))
        self.grilla.dibujar(filas)
        self.plantilla.cargar([[DIAS_CORTOS[p.dia_semana], texto_rango(p.inicio, p.fin),
                                f"{comun.fecha_corta(p.vigente_desde)} a {comun.fecha_corta(p.vigente_hasta)}"]
                               for p in self.s.propietario.plantilla_vigente(prop.id, hoy)])
        r = self.s.propietario.resumen_mes(prop.id, hoy.year, hoy.month)
        self.resumen.set(f"{horas(r['horas_cedidas'])} cedidas\n"
                         f"{horas(r['horas_ocupadas'])} con vehículo\n"
                         f"Pago: {pesos(r['pago'])}")

    # ------------------------------------------------------------------
    def liberar(self):
        def accion():
            prop, f = self.propietario(), self.f_liberar
            fecha = self.app.fecha(f["fecha"])
            r = self.s.propietario.liberar(prop.id, fecha, self.app.hora(f["desde"]), self.app.hora(f["hasta"]))
            return (f"{r['espacio']} liberado el {mostrar_fecha(fecha)}, "
                    f"{texto_rango(r['inicio'], r['fin'])}.\n"
                    f"Pago por estas horas: {pesos(r['bloques_nuevos'] / 2 * config.PAGO_PROPIETARIO_HORA)}.")
        self.app.ejecutar(accion)

    def bloquear(self):
        def accion():
            prop, f = self.propietario(), self.f_bloquear
            fecha = self.app.fecha(f["fecha"])
            r = self.s.propietario.bloquear(prop.id, fecha, self.app.hora(f["desde"]),
                                            self.app.hora(f["hasta"]), f["motivo"] or "Uso del propietario")
            lineas = [f"{r['espacio']} recuperado el {mostrar_fecha(fecha)}, "
                      f"{texto_rango(r['inicio'], r['fin'])}.", ""]
            lineas += self.app.texto_traslados(r["traslados"])
            if r["alertas"]:
                lineas += ["", f"Atención: en {len(r['alertas'])} bloque(s) hay más reservas que "
                           "espacios; se usará la playa vecina."]
            return "\n".join(lineas)
        self.app.ejecutar(accion)

    def definir_plantilla(self):
        def accion():
            prop, f = self.propietario(), self.f_plantilla
            dias = [i for i, var in enumerate(self.dias) if var.get()]
            if not dias:
                raise ValueError("Marque al menos un día de la semana.")
            inicio, fin = self.app.hora(f["sale"]), self.app.hora(f["vuelve"])
            desde = self.app.fecha(f["desde"])
            hasta = self.app.fecha(f["hasta"]) if f["hasta"] else desde + timedelta(days=90)
            horas = len(dias) * max(0, fin - inicio) / 2
            if not messagebox.askyesno("Confirmar plantilla", (
                    f"Cederá {horas:g} h por semana, aprox. "
                    f"{pesos(horas * 52 / 12 * config.PAGO_PROPIETARIO_HORA)} al mes.\n"
                    f"Vigencia: {mostrar_fecha(desde)} a {mostrar_fecha(hasta)}.\n\n"
                    "¿Confirmar la nueva plantilla?"), parent=self):
                return None
            r = self.s.propietario.definir_plantilla(prop.id, dias, inicio, fin, desde, hasta)
            lineas = [f"Plantilla guardada: {r['horas_semana']:g} h por semana, "
                      f"pago estimado {pesos(r['pago_mensual_estimado'])} al mes.", ""]
            lineas += self.app.texto_traslados(r["traslados"])
            for fch, b, d, a in r["alertas"][:5]:
                lineas.append(f"Atención {fch} {bloque_a_hora(b)}: {a} reservas y {d} espacios.")
            return "\n".join(lineas)
        self.app.ejecutar(accion)


# ======================================================================
#  Cliente
# ======================================================================
class PestanaCliente(Pestana):
    COLUMNAS = ["Reserva", "Tipo", "Fecha", "Horario", "Estado", "Valor"]

    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.cid = None

        izq = ttk.Frame(self)
        izq.pack(side="left", fill="y", padx=(0, 12))
        ttk.Label(izq, text="Clientes", style="Seccion.TLabel").pack(anchor="w", pady=(0, 4))
        self.tabla = Tabla(izq, ["Nombre", "Patente", "Teléfono"], alto=17,
                           anchos={"Nombre": 150, "Patente": 80, "Teléfono": 115})
        self.tabla.pack(fill="both", expand=True)
        self.tabla.al_elegir(self.elegir)
        marco = caja(izq, "Cliente nuevo")
        marco.pack(fill="x", pady=(10, 0))
        self.f_registro = Formulario(marco, [("nombre", "Nombre", ""), ("telefono", "Teléfono", ""),
                                             ("patente", "Patente", "")], ancho=22)
        self.f_registro.pack(fill="x")
        ttk.Button(marco, text="Registrar", command=self.registrar).pack(anchor="e", pady=(6, 0))

        der = ttk.Frame(self)
        der.pack(side="left", fill="both", expand=True)
        self.encabezado = tk.StringVar(value="Elija un cliente o registre uno nuevo.")
        ttk.Label(der, textvariable=self.encabezado, style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(der, text="Reservas", style="Sub2.TLabel").pack(anchor="w", pady=(8, 2))
        self.reservas = Tabla(der, self.COLUMNAS, alto=13, anchos=ANCHOS_RESERVA)
        self.reservas.pack(fill="both", expand=True)

        acciones = ttk.Frame(der)
        acciones.pack(fill="x", pady=(10, 0))
        for i in range(3):
            acciones.columnconfigure(i, weight=1)

        marco = caja(acciones, "Nueva reserva", ayuda=f"Servicio de {texto_rango(VENTANA_INICIO, VENTANA_FIN)}. "
                     f"Se reserva con al menos {config.ANTICIPACION_MIN_DIAS} día de anticipación. "
                     "Antes de confirmar se muestra el precio.")
        marco.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.f_reserva = Formulario(marco, [("fecha", "Fecha", "mañana"), ("inicio", "Llega", "09:00"),
                                            ("fin", "Retira", "18:00")])
        self.f_reserva.pack(fill="x")
        ttk.Button(marco, text="Cotizar", command=self.reservar).pack(anchor="e", pady=(6, 0))

        marco = caja(acciones, "Reserva elegida", ayuda=(
            f"Cancelar: gratis hasta {config.CANCELACION_GRATIS_HORAS} h antes; después se cobra el "
            f"{int(config.PENALIZACION_CANCELACION * 100)} %.\nRetirar antes: se cobra solo lo usado."))
        marco.grid(row=0, column=1, sticky="nsew", padx=(0, 8))
        self.f_cancelar = Formulario(marco, [("motivo", "Motivo", "Cambio de planes")])
        self.f_cancelar.pack(fill="x")
        ttk.Button(marco, text="Cancelar", command=self.cancelar).pack(fill="x", pady=(6, 2))
        ttk.Button(marco, text="Retirar antes", command=self.liberar).pack(fill="x", pady=2)

        marco = caja(acciones, "Abono mensual", ayuda=(
            f"Cupo de {config.ABONO_INICIO} a {config.ABONO_FIN} todos los días hábiles del mes, pagado "
            f"por adelantado con {int(config.DESCUENTO_ABONO * 100)} % de descuento. "
            f"Máximo {config.CUPOS_ABONO_MAX} abonos por mes."))
        marco.grid(row=0, column=2, sticky="nsew")
        siguiente = (self.s.hoy().replace(day=1) + timedelta(days=32)).replace(day=1)
        self.f_abono = Formulario(marco, [("mes", "Mes (MM-AAAA)", siguiente.strftime("%m-%Y"))])
        self.f_abono.pack(fill="x")
        ttk.Button(marco, text="Cotizar", command=self.abono).pack(anchor="e", pady=(6, 0))

    # ------------------------------------------------------------------
    def refrescar(self):
        clientes = self.s.repo.clientes
        self.tabla.cargar([[c.nombre, c.patente, c.telefono] for c in clientes],
                          ids=[c.id for c in clientes])
        if self.cid and not self.tabla.arbol.exists(self.cid):
            self.cid = None                              # p. ej. tras reiniciar la demo
        self.tabla.elegir(self.cid)
        self.mostrar()

    def elegir(self):
        self.cid = self.tabla.seleccion()
        self.mostrar()

    def cliente(self):
        if not self.cid:
            raise FaltaSeleccion("Seleccione primero un cliente de la lista.")
        return self.s.buscar_cliente(self.cid)

    def reserva_elegida(self):
        rid = self.reservas.seleccion()
        if not rid:
            raise FaltaSeleccion("Seleccione una reserva en la tabla.")
        return rid

    def mostrar(self):
        if not self.cid:
            self.encabezado.set("Elija un cliente o registre uno nuevo.")
            self.reservas.cargar([])
            return
        cli = self.s.buscar_cliente(self.cid)
        self.encabezado.set(f"{cli.nombre} · {cli.patente}")
        reservas = list(reversed(self.s.cliente.reservas_de(cli.id)))
        self.reservas.cargar([fila_reserva(self.s, r, self.COLUMNAS) for r in reservas],
                             ids=[r.id for r in reservas],
                             etiquetas=["aviso" if r.estado == Estado.EN_CURSO else "" for r in reservas])

    # ------------------------------------------------------------------
    def registrar(self):
        def accion():
            f = self.f_registro
            if not f["nombre"] or not f["patente"]:
                raise ValueError("El nombre y la patente son obligatorios.")
            cliente = self.s.cliente.registrar(f["nombre"], f["telefono"] or "-", f["patente"])
            self.cid = cliente.id
            for clave in ("nombre", "telefono", "patente"):
                f.poner(clave, "")
            return f"Cliente {cliente.nombre} registrado."
        self.app.ejecutar(accion)

    def reservar(self):
        def accion():
            cli, f = self.cliente(), self.f_reserva
            fecha = self.app.fecha(f["fecha"])
            inicio, fin = self.app.hora(f["inicio"]), self.app.hora(f["fin"])
            cot = self.s.cliente.cotizar(cli.id, fecha, inicio, fin)
            lineas = [f"{mostrar_fecha(fecha)}, {texto_rango(inicio, fin)}", "",
                      f"Recepción y entrega: {pesos(config.CARGO_FIJO_SESION)}"]
            for franja, (bloques, monto) in cot.detalle.items():
                lineas.append(f"{bloques / 2:g} h en horario {franja}: {pesos(monto)}")
            lineas += ["", f"Total: {pesos(cot.valor)}", "", "¿Confirmar la reserva?"]
            if not messagebox.askyesno("Cotización", "\n".join(lineas), parent=self):
                return None
            r = self.s.cliente.reservar(cli.id, fecha, inicio, fin)
            return f"Reserva {r.id} confirmada."
        self.app.ejecutar(accion)

    def cancelar(self):
        def accion():
            cli, rid = self.cliente(), self.reserva_elegida()
            if not messagebox.askyesno("Cancelar", f"¿Cancelar la reserva {rid}?", parent=self):
                return None
            r = self.s.cliente.cancelar(cli.id, rid, self.f_cancelar["motivo"] or "Cambio de planes")
            return f"Reserva {rid} cancelada ({r['regla']}).\nCobro: {pesos(r['cobro'])}."
        self.app.ejecutar(accion)

    def liberar(self):
        def accion():
            cli, rid = self.cliente(), self.reserva_elegida()
            r = self.s.cliente.liberar_anticipadamente(cli.id, rid)
            return f"Reserva {rid} finalizada. {r['detalle']}.\nCobro: {pesos(r['cobro'])}."
        self.app.ejecutar(accion)

    def abono(self):
        def accion():
            cli = self.cliente()
            try:
                mes = datetime.strptime(self.f_abono["mes"], "%m-%Y")
            except ValueError:
                raise ValueError("Use el formato MM-AAAA para el mes.")
            cot = self.s.cliente.cotizar_abono(cli.id, mes.year, mes.month)
            if not messagebox.askyesno("Abono mensual", (
                    f"{len(cot.dias)} días hábiles de {mes:%m-%Y}\n"
                    f"Valor por día: {pesos(cot.valor_dia)}\nTotal: {pesos(cot.valor)}\n\n"
                    "Un día no usado no se devuelve. ¿Contratar?"), parent=self):
                return None
            abono, reservas = self.s.cliente.contratar_abono(cli.id, mes.year, mes.month)
            return f"Abono contratado: {len(reservas)} días reservados."
        self.app.ejecutar(accion)


# ======================================================================
#  Administrador / operador
# ======================================================================
class VistaOcupacion(VistaConFecha):
    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.nota = tk.StringVar()
        ttk.Label(self.barra, textvariable=self.nota, style="Alerta.TLabel").pack(side="left", padx=(20, 0))
        self.grilla = Grilla(self, alto=460, leyenda_extra=[
            (f"Margen bajo (< {config.BETA})", COLORES["colchon"]), ("Desborde", COLORES["desborde"])])
        self.grilla.pack(fill="both", expand=True)

    def mostrar(self, fecha):
        pool = self.s.pool
        filas = []
        for e in pool.ids_espacios():
            filas.append((e, [self.app.celda(e, fecha, b) for b in BLOQUES]))
        respaldo = [g for g in pool.segmentos_dia(fecha.isoformat()) if g.espacio_id == config.ESPACIO_RESPALDO]
        if respaldo:
            celdas = []
            for b in BLOQUES:
                celda = ("vacio", "", f"Playa vecina {texto_rango(b, b + 1)}: sin uso")
                for g in respaldo:
                    if g.inicio <= b < g.fin:
                        celda = ("ocupado", g.reserva_id,
                                 f"Playa vecina {texto_rango(b, b + 1)}: reserva {g.reserva_id}")
                celdas.append(celda)
            filas.append(("Playa vecina", celdas))
        demanda, margen = [], []
        for b in BLOQUES:
            d, a = pool.capacidad(fecha, b), pool.demanda(fecha, b)
            m = d - a
            hora = texto_rango(b, b + 1)
            demanda.append(("num", str(a), f"{hora}: {a} reservas"))
            tipo = "desborde" if m < 0 else ("colchon" if m < config.BETA else "num")
            margen.append((tipo, str(m), f"{hora}: {d} espacios cedidos, {a} reservas, margen {m}"))
        filas.append(("Reservas", demanda))
        filas.append(("Margen", margen))
        self.grilla.dibujar(filas)
        pendientes = self.s.admin.pendientes(fecha) if fecha >= self.s.hoy() else []
        self.nota.set(f"{len(pendientes)} reserva(s) sin espacio asignado" if pendientes else "")


AYUDA_ESTABILIDAD = ("Estabilidad: probabilidad de que el dueño no regrese mientras el vehículo está "
                     "en su espacio, según el historial de horarios. Mientras más alta, menos traslados.")


class VistaAsignacion(Pestana):
    COLUMNAS = ["Reserva", "Patente", "Tipo", "Fecha", "Horario"]

    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.rid_candidatos = None
        titulo = ttk.Frame(self)
        titulo.pack(fill="x")
        ttk.Label(titulo, text="Sin espacio asignado · próximos 7 días", style="Sub2.TLabel").pack(side="left")
        self.extra = tk.StringVar()
        ttk.Label(titulo, textvariable=self.extra, style="Nota.TLabel").pack(side="left", padx=(12, 0))
        self.tabla = Tabla(self, self.COLUMNAS + ["Falta asignar"], alto=11, anchos=ANCHOS_RESERVA)
        self.tabla.pack(fill="both", expand=True, pady=(2, 0))

        abajo = ttk.Frame(self)
        abajo.pack(fill="x", pady=(8, 0))
        abajo.columnconfigure(0, weight=1)
        abajo.columnconfigure(1, weight=1)

        marco = caja(abajo, "Asignación automática", ayuda=(
            "El motor coloca cada vehículo en el espacio más estable para su horario y, si el dueño "
            "podría volver antes, planifica un traslado. " + AYUDA_ESTABILIDAD))
        marco.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        ttk.Button(marco, text="Proponer plan para la reserva elegida",
                   command=self.proponer).pack(anchor="w", pady=(0, 8))
        fila = ttk.Frame(marco)
        fila.pack(anchor="w")
        self.f_fecha = Formulario(fila, [("fecha", "Fecha", "mañana")])
        self.f_fecha.pack(side="left")
        ttk.Button(fila, text="Asignar todo el día", command=self.asignar_fecha).pack(side="left", padx=8)

        marco = caja(abajo, "Asignación manual", ayuda="Para reservas que aún no tienen ningún espacio. "
                     + AYUDA_ESTABILIDAD)
        marco.grid(row=0, column=1, sticky="nsew")
        ttk.Button(marco, text="Ver espacios libres", command=self.ver_candidatos).pack(anchor="w")
        self.candidatos = Tabla(marco, ["Espacio", "Estabilidad"], alto=5,
                                anchos={"Espacio": 100, "Estabilidad": 150})
        self.candidatos.pack(fill="x", pady=6)
        ttk.Button(marco, text="Asignar", command=self.asignar_manual).pack(anchor="e")

    def refrescar(self):
        pendientes = self.s.admin.pendientes()
        limite = (self.s.hoy() + timedelta(days=7)).isoformat()
        proximas = [(r, rangos) for r, rangos in pendientes if r.fecha <= limite]
        self.tabla.cargar([fila_reserva(self.s, r, self.COLUMNAS) + [falta_asignar(r, rangos)]
                           for r, rangos in proximas], ids=[r.id for r, _ in proximas])
        resto = len(pendientes) - len(proximas)
        self.extra.set(f"(+{resto} en fechas posteriores)" if resto > 0
                       else ("Ninguna" if not pendientes else ""))

    def elegida(self):
        rid = self.tabla.seleccion()
        if not rid:
            raise FaltaSeleccion("Seleccione una reserva en la tabla de pendientes.")
        return rid

    def proponer(self):
        def accion():
            reserva, plan = self.s.admin.proponer(self.elegida())
            lineas = [f"Plan para {reserva.id}:", ""]
            for e, a, b in plan:
                lineas.append(f"{e}  {texto_rango(a, b)}  (estabilidad "
                              f"{self.s.supervivencia.promedio(e, a, b) * 100:.0f} %)")
            lineas += ["", "¿Aplicar el plan?"]
            if not messagebox.askyesno("Asignación automática", "\n".join(lineas), parent=self):
                return None
            _, segmentos = self.s.admin.asignar_automatico(reserva.id)
            return f"{reserva.id} asignada en {len(segmentos)} tramo(s)."
        self.app.ejecutar(accion)

    def asignar_fecha(self):
        def accion():
            fecha = self.app.fecha(self.f_fecha["fecha"])
            resultados = self.s.admin.asignar_pendientes(fecha)
            lineas = [f"{len(resultados)} reserva(s) asignadas para el {mostrar_fecha(fecha)}.", ""]
            for reserva, segmentos in resultados[:30]:
                lineas.append(f"{reserva.id}: " + ", ".join(f"{g.espacio_id} {texto_rango(g.inicio, g.fin)}"
                                                           for g in segmentos))
            if len(resultados) > 30:
                lineas.append(f"... y {len(resultados) - 30} más.")
            return "\n".join(lineas)
        self.app.ejecutar(accion)

    def ver_candidatos(self):
        def accion():
            rid = self.elegida()
            candidatos = self.s.admin.candidatos(rid)
            self.rid_candidatos = rid
            self.candidatos.cargar([[e, f"{p * 100:.0f} %"] for e, p in candidatos], ids=[e for e, _ in candidatos])
            if not candidatos:
                return f"No hay espacios libres durante todo el período de {rid}. Use el motor."
        self.app.ejecutar(accion)

    def asignar_manual(self):
        def accion():
            espacio = self.candidatos.seleccion()
            if not self.rid_candidatos or not espacio:
                raise FaltaSeleccion("Primero vea los candidatos y elija un espacio.")
            self.s.admin.asignar_manual(self.rid_candidatos, espacio)
            rid, self.rid_candidatos = self.rid_candidatos, None
            self.candidatos.cargar([])
            return f"Reserva {rid} asignada a {espacio}."
        self.app.ejecutar(accion)


class VistaReasignar(Pestana):
    COLUMNAS = ["Reserva", "Patente", "Fecha", "Horario", "Estado", "Espacio"]

    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.rid = None
        ttk.Label(self, text="Reservas con espacio asignado", style="Sub2.TLabel").pack(anchor="w")
        self.tabla = Tabla(self, self.COLUMNAS, alto=11, anchos=ANCHOS_RESERVA)
        self.tabla.pack(fill="both", expand=True, pady=(2, 8))
        self.tabla.al_elegir(self.elegir)

        abajo = ttk.Frame(self)
        abajo.pack(fill="x")
        for i in range(3):
            abajo.columnconfigure(i, weight=1)
        marco = caja(abajo, "Dónde está ahora")
        marco.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.actual = Tabla(marco, ["Espacio", "Horario", "Cómo llegó"], alto=5,
                            anchos={"Espacio": 80, "Horario": 100, "Cómo llegó": 160})
        self.actual.pack(fill="both", expand=True)

        marco = caja(abajo, "Tramo a mover", ayuda="Mueve la reserva completa o solo un tramo, por "
                     "ejemplo ante una contingencia. Solo se ofrecen espacios cedidos y libres en todo el tramo.")
        marco.grid(row=0, column=1, sticky="nsew", padx=(0, 8))
        self.f_tramo = Formulario(marco, [("desde", "Desde", ""), ("hasta", "Hasta", ""),
                                          ("motivo", "Motivo", "Contingencia operativa")], ancho=20)
        self.f_tramo.pack(fill="x")
        ttk.Button(marco, text="Buscar espacios", command=self.buscar).pack(anchor="e", pady=(8, 0))

        marco = caja(abajo, "Espacios libres", ayuda=AYUDA_ESTABILIDAD)
        marco.grid(row=0, column=2, sticky="nsew")
        self.candidatos = Tabla(marco, ["Espacio", "Estabilidad"], alto=4,
                                anchos={"Espacio": 100, "Estabilidad": 150})
        self.candidatos.pack(fill="both", expand=True)
        ttk.Button(marco, text="Mover aquí", command=self.reasignar).pack(anchor="e", pady=(6, 0))

    def refrescar(self):
        hoy_iso = self.s.hoy().isoformat()
        activas = [r for r in self.s.repo.reservas if r.esta_activa() and r.fecha >= hoy_iso
                   and self.s.pool.segmentos_de(r)]
        activas.sort(key=lambda r: (r.fecha, r.inicio))
        activas = activas[:150]
        self.tabla.cargar([fila_reserva(self.s, r, self.COLUMNAS) for r in activas],
                          ids=[r.id for r in activas])
        if self.rid and not self.tabla.arbol.exists(self.rid):
            self.rid = None
        self.mostrar_actual()

    def elegir(self):
        rid = self.tabla.seleccion()
        if rid == self.rid:
            return
        self.rid = rid
        self.candidatos.cargar([])
        if rid:
            reserva = self.s.buscar_reserva(rid)
            minimo = reserva.inicio
            if reserva.dia() == self.s.hoy():
                minimo = max(reserva.inicio, bloque_de(self.s.ahora()))
            self.f_tramo.poner("desde", bloque_a_hora(minimo))
            self.f_tramo.poner("hasta", bloque_a_hora(reserva.fin))
        self.mostrar_actual()

    def mostrar_actual(self):
        if not self.rid:
            self.actual.cargar([])
            return
        reserva = self.s.buscar_reserva(self.rid)
        self.actual.cargar([[g.espacio_id, texto_rango(g.inicio, g.fin), comun.como_llego(g.motivo)]
                            for g in self.s.pool.segmentos_de(reserva)])

    def tramo(self):
        if not self.rid:
            raise FaltaSeleccion("Seleccione la reserva a reasignar.")
        return self.app.hora(self.f_tramo["desde"]), self.app.hora(self.f_tramo["hasta"])

    def buscar(self):
        def accion():
            desde, hasta = self.tramo()
            candidatos = self.s.admin.candidatos(self.rid, desde, hasta)
            self.candidatos.cargar([[e, f"{p * 100:.0f} %"] for e, p in candidatos], ids=[e for e, _ in candidatos])
            if not candidatos:
                return "No hay espacios libres en ese tramo."
        self.app.ejecutar(accion)

    def reasignar(self):
        def accion():
            desde, hasta = self.tramo()
            espacio = self.candidatos.seleccion()
            if not espacio:
                raise FaltaSeleccion("Busque los espacios libres y elija uno.")
            r = self.s.admin.reasignar(self.rid, espacio, desde, hasta,
                                       self.f_tramo["motivo"] or "Contingencia operativa")
            self.candidatos.cargar([])
            return (f"{self.rid}: {'/'.join(r['origen'])} → {r['destino']} "
                    f"{texto_rango(r['desde'], r['hasta'])}.")
        self.app.ejecutar(accion)


class VistaSesiones(Pestana):
    COLUMNAS = ["Reserva", "Patente", "Tipo", "Horario", "Estado", "Espacio"]

    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.titulo = tk.StringVar()
        ttk.Label(self, textvariable=self.titulo, style="Sub2.TLabel").pack(anchor="w")
        self.tabla = Tabla(self, self.COLUMNAS, alto=14, anchos=ANCHOS_RESERVA)
        self.tabla.pack(fill="both", expand=True, pady=(2, 8))
        botones = ttk.Frame(self)
        botones.pack(fill="x")
        ttk.Button(botones, text="Recibir vehículo", command=self.recepcion).pack(side="left")
        ttk.Button(botones, text="Entregar vehículo", command=self.entrega).pack(side="left", padx=8)
        ttk.Button(botones, text="No llegó", command=self.no_presentacion).pack(side="left")
        icono_ayuda(botones, (
            f"Recibir: desde {config.RECEPCION_ANTICIPADA_MIN} min antes del inicio.\n"
            f"Entregar: cada media hora de exceso se cobra con {int(config.RECARGO_EXCESO * 100)} % de recargo.\n"
            f"No llegó: tras {config.TOLERANCIA_NO_PRESENTACION_MIN} min de tolerancia se cobra el "
            f"{int(config.COBRO_NO_PRESENTACION * 100)} % y el cupo vuelve al pool.")).pack(side="left", padx=8)

    def refrescar(self):
        hoy = self.s.hoy()
        self.titulo.set(f"Hoy, {mostrar_fecha(hoy)}")
        delhoy = sorted((r for r in self.s.pool.reservas_dia(hoy.isoformat()) if r.esta_activa()),
                        key=lambda r: r.inicio)
        self.tabla.cargar([fila_reserva(self.s, r, self.COLUMNAS) for r in delhoy], ids=[r.id for r in delhoy])

    def elegida(self):
        rid = self.tabla.seleccion()
        if not rid:
            raise FaltaSeleccion("Seleccione una reserva de hoy.")
        return rid

    def recepcion(self):
        def accion():
            reserva, espacio = self.s.admin.registrar_recepcion(self.elegida())
            return f"Vehículo {reserva.patente} recibido.\nEstacionar en {espacio}."
        self.app.ejecutar(accion)

    def entrega(self):
        def accion():
            rid = self.elegida()
            r = self.s.admin.registrar_entrega(rid)
            return (f"Vehículo entregado {comun.motivo(r['motivo'])}.\n{r['detalle']}.\n"
                    f"Cobro: {pesos(r['cobro'])}.")
        self.app.ejecutar(accion)

    def no_presentacion(self):
        def accion():
            rid = self.elegida()
            r = self.s.admin.registrar_no_presentacion(rid)
            return f"{rid}: el cliente no llegó.\nCobro: {pesos(r['cobro'])} ({r['regla']})."
        self.app.ejecutar(accion)


class VistaReservasFecha(VistaConFecha):
    COLUMNAS = ["Reserva", "Patente", "Tipo", "Horario", "Estado", "Valor", "Espacio"]

    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.tabla = Tabla(self, self.COLUMNAS, alto=13, anchos=ANCHOS_RESERVA)
        self.tabla.pack(fill="both", expand=True)
        self.tabla.al_elegir(self.detalle)
        ttk.Label(self, text="Recorrido de la reserva elegida", style="Sub2.TLabel").pack(anchor="w", pady=(8, 2))
        self.segmentos = Tabla(self, ["Espacio", "Horario", "Cómo llegó", "Situación"], alto=5,
                               anchos={"Espacio": 80, "Horario": 100, "Cómo llegó": 200, "Situación": 100})
        self.segmentos.pack(fill="x")

    def mostrar(self, fecha):
        reservas = sorted(self.s.pool.reservas_dia(fecha.isoformat()), key=lambda r: r.inicio)
        self.tabla.cargar([fila_reserva(self.s, r, self.COLUMNAS) for r in reservas], ids=[r.id for r in reservas])
        self.detalle()

    def detalle(self):
        rid = self.tabla.seleccion()
        self.segmentos.cargar([[g.espacio_id, texto_rango(g.inicio, g.fin),
                                comun.como_llego(g.motivo),
                                "Vigente" if g.vigente else "Reemplazado"]
                               for g in self.s.repo.asignaciones if g.reserva_id == rid] if rid else [])


class VistaCapacidad(VistaConFecha):
    def __init__(self, padre, app):
        super().__init__(padre, app)
        icono_ayuda(self.barra, f"Por cada media hora: espacios cedidos por los dueños y reservas vigentes. "
                    f"Se vende hasta dejar {config.BETA} espacios de margen, para absorber regresos "
                    "anticipados.").pack(side="left", padx=(12, 0))
        self.tabla = Tabla(self, ["Hora", "Espacios cedidos", "Reservas", "Margen", "Estado"], alto=20,
                           anchos={"Hora": 80, "Espacios cedidos": 130, "Reservas": 100, "Margen": 80,
                                   "Estado": 140})
        self.tabla.pack(fill="both", expand=True)

    def mostrar(self, fecha):
        filas, etiquetas = [], []
        for b, d, a, m in self.s.admin.capacidad_dia(fecha, VENTANA_INICIO, VENTANA_FIN):
            estado = "Desborde" if m < 0 else ("Margen bajo" if m < config.BETA else "")
            filas.append([bloque_a_hora(b), d, a, m, estado])
            etiquetas.append("alerta" if m < 0 else ("aviso" if m < config.BETA else ""))
        self.tabla.cargar(filas, etiquetas=etiquetas)


class VistaRechazos(Pestana):
    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.total = tk.StringVar()
        ttk.Label(self, textvariable=self.total, style="Sub2.TLabel").pack(anchor="w", pady=(0, 4))
        self.tabla = Tabla(self, ["Pedida", "Para el", "Horario", "Tipo", "Cliente", "Motivo"], alto=20,
                           anchos={"Pedida": 110, "Para el": 100, "Horario": 100, "Tipo": 80, "Cliente": 160,
                                   "Motivo": 260})
        self.tabla.pack(fill="both", expand=True)

    def refrescar(self):
        filas = list(reversed(self.s.repo.solicitudes_rechazadas))
        nombres = {c.id: c.nombre for c in self.s.repo.clientes}
        self.total.set(f"{len(filas)} solicitudes rechazadas")
        self.tabla.cargar([[comun.fecha_corta(x.fecha_hora), comun.fecha_corta(x.fecha_servicio),
                            f"{x.hora_inicio}-{x.hora_fin}", comun.producto(x.producto),
                            nombres.get(x.cliente_id, x.cliente_id), comun.motivo(x.motivo)] for x in filas])


class VistaEventos(Pestana):
    LIMITE = 300

    def __init__(self, padre, app):
        super().__init__(padre, app)
        ttk.Label(self, text=f"Últimos {self.LIMITE} eventos", style="Sub2.TLabel").pack(anchor="w", pady=(0, 4))
        self.tabla = Tabla(self, ["Momento", "Evento", "Reserva", "Espacio", "Valor", "Detalle"], alto=20,
                           anchos={"Momento": 100, "Evento": 260, "Reserva": 70, "Espacio": 70,
                                   "Valor": 80, "Detalle": 420})
        self.tabla.pack(fill="both", expand=True)

    def refrescar(self):
        filas = list(reversed(self.s.repo.eventos[-self.LIMITE:]))
        self.tabla.cargar([[comun.fecha_corta(e.fecha_hora), comun.evento(e.tipo, e.motivo), e.reserva_id,
                            e.espacio_id, pesos(e.valor) if e.valor else "", comun.detalle_evento(e)] for e in filas])


class VistaDistribucion(Pestana):
    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.mes = None                                  # (año, mes); None = mes actual del reloj
        barra = ttk.Frame(self)
        barra.pack(fill="x", pady=(0, 8))
        ttk.Button(barra, text="◀", width=3, command=lambda: self.mover(-1)).pack(side="left")
        ttk.Button(barra, text="Mes actual", command=lambda: self.mover(0)).pack(side="left", padx=4)
        ttk.Button(barra, text="▶", width=3, command=lambda: self.mover(1)).pack(side="left")
        self.titulo = tk.StringVar()
        ttk.Label(barra, textvariable=self.titulo, style="Sub2.TLabel").pack(side="left", padx=(14, 0))
        self.ayuda = tk.StringVar()
        lbl = icono_ayuda(barra, lambda: self.ayuda.get())
        lbl.pack(side="left", padx=(6, 0))
        self.tabla = Tabla(self, ["Concepto", "Monto"], alto=6, anchos={"Concepto": 260, "Monto": 140})
        self.tabla.pack(anchor="w")

    def periodo(self):
        hoy = self.s.hoy()
        return self.mes or (hoy.year, hoy.month)

    def mover(self, meses):
        if meses == 0:
            self.mes = None
        else:
            anio, mes = self.periodo()
            indice = anio * 12 + (mes - 1) + meses
            self.mes = (indice // 12, indice % 12 + 1)
        self.app.refrescar()

    def refrescar(self):
        hoy = self.s.hoy()
        anio, mes = self.periodo()
        r = self.s.admin.distribucion_mes(anio, mes)
        base = (f"Propietarios: {pesos(config.PAGO_PROPIETARIO_HORA)} por hora cedida. "
                "Canon a la comunidad, valets y seguro: montos fijos del mes.")
        if (anio, mes) == (hoy.year, hoy.month):
            estado = "en curso"
            self.ayuda.set("El ingreso incluye las reservas confirmadas a su valor acordado; los pagos y "
                           "costos son del mes completo. " + base)
        elif (anio, mes) < (hoy.year, hoy.month):
            estado = "cerrado"
            self.ayuda.set(base)
        else:
            estado = "futuro"
            self.ayuda.set("Solo incluye abonos y reservas ya vendidos. " + base)
        self.titulo.set(f"{MESES[mes - 1]} {anio} · {estado}")
        self.tabla.cargar([
            ["Ingresos", pesos(r["ingreso"])],
            ["− Pago a propietarios", pesos(r["propietarios"])],
            ["− Canon a la comunidad", pesos(r["canon"])],
            ["− Valets y seguro", pesos(r["costos"])],
            ["= Margen del operador", pesos(r["margen"])],
        ], etiquetas=["", "", "", "", "alerta" if r["margen"] < 0 else ""])


class PestanaAdmin(Pestana):
    def __init__(self, padre, app):
        super().__init__(padre, app, padding=4)
        self.sub = ttk.Notebook(self)
        self.sub.pack(fill="both", expand=True)
        for clase, nombre in [(VistaOcupacion, "Ocupación"), (VistaSesiones, "Acceso"),
                              (VistaAsignacion, "Pendientes"), (VistaReasignar, "Reasignar"),
                              (VistaReservasFecha, "Reservas"), (VistaCapacidad, "Capacidad"),
                              (VistaRechazos, "Rechazos"), (VistaEventos, "Historial"),
                              (VistaDistribucion, "Ingresos del mes")]:
            self.sub.add(clase(self.sub, app), text=f" {nombre} ")
        self.sub.bind("<<NotebookTabChanged>>", lambda e: self.app.refrescar())

    def refrescar(self):
        if self.sub.select():
            self.nametowidget(self.sub.select()).refrescar()


# ======================================================================
#  Dashboard operacional y económico
# ======================================================================
class PestanaDashboard(Pestana):
    def __init__(self, padre, app):
        super().__init__(padre, app, padding=8)
        self.panel = PanelDashboard(self, app, abrir_ventana=app.abrir_dashboard)
        self.panel.pack(fill="both", expand=True)

    def refrescar(self):
        self.panel.refrescar()


# ======================================================================
#  Reloj del sistema
# ======================================================================
class PestanaReloj(Pestana):
    def __init__(self, padre, app):
        super().__init__(padre, app, padding=20)
        fila = ttk.Frame(self)
        fila.pack(anchor="w", pady=(0, 6))
        ttk.Label(fila, text="Reloj del sistema", style="Seccion.TLabel").pack(side="left")
        icono_ayuda(fila, "Para la demostración, el reloj puede adelantarse o fijarse en cualquier "
                    "momento. Se conserva al cerrar el programa.").pack(side="left", padx=(6, 0))
        self.actual = tk.StringVar()
        ttk.Label(self, textvariable=self.actual, style="RelojGrande.TLabel").pack(anchor="w", pady=(0, 16))

        caja = ttk.LabelFrame(self, text="Avanzar", padding=10)
        caja.pack(anchor="w", fill="x")
        for texto, minutos in [("+15 min", 15), ("+30 min", 30), ("+1 hora", 60), ("+3 horas", 180), ("+1 día", 1440)]:
            ttk.Button(caja, text=texto, command=lambda m=minutos: self.app.avanzar(m)).pack(side="left", padx=(0, 6))
        self.minutos = tk.StringVar(value="45")
        ttk.Entry(caja, textvariable=self.minutos, width=6).pack(side="left", padx=(20, 4))
        ttk.Button(caja, text="Avanzar minutos", command=self.avanzar_libre).pack(side="left")

        caja = ttk.LabelFrame(self, text="Fijar fecha y hora", padding=10)
        caja.pack(anchor="w", fill="x", pady=10)
        self.momento = tk.StringVar()
        ttk.Entry(caja, textvariable=self.momento, width=20).pack(side="left")
        ttk.Label(caja, text="AAAA-MM-DD HH:MM", style="Nota.TLabel").pack(side="left", padx=6)
        ttk.Button(caja, text="Fijar", command=self.fijar).pack(side="left", padx=6)

        if self.s.es_demo:
            fila = ttk.Frame(self)
            fila.pack(anchor="w")
            ttk.Button(fila, text="Reiniciar demo", command=self.app.reiniciar_demo).pack(side="left")
            icono_ayuda(fila, lambda: "Vuelve los datos y el reloj al punto de partida de la demo "
                        f"({mostrar_momento(sistema_demo_inicio(self.s))}). Se descarta lo registrado "
                        "después, para repetir la demostración desde el mismo estado."
                        ).pack(side="left", padx=(6, 0))
        else:
            ttk.Button(self, text="Volver a la hora real", command=self.real).pack(anchor="w")

    def refrescar(self):
        tipo = "simulado" if self.s.reloj.es_simulado else "hora real"
        self.actual.set(f"{mostrar_momento(self.s.ahora())}  ·  {tipo}")
        self.momento.set(self.s.ahora().strftime("%Y-%m-%d %H:%M"))

    def avanzar_libre(self):
        def accion():
            texto = self.minutos.get().strip()
            if not texto.isdigit():
                raise ValueError("Ingrese un número entero de minutos.")
            self.s.reloj.avanzar(int(texto))
        self.app.ejecutar(accion)

    def fijar(self):
        def accion():
            try:
                momento = leer_momento(self.momento.get())
            except ValueError:
                raise ValueError("Formato inválido. Use AAAA-MM-DD HH:MM.")
            self.s.reloj.fijar(momento)
        self.app.ejecutar(accion)

    def real(self):
        self.app.ejecutar(self.s.reloj.usar_reloj_real)


# ======================================================================
#  Ventana principal
# ======================================================================
class Aplicacion(tk.Tk):
    def __init__(self, sistema):
        super().__init__()
        self.s = sistema
        self.paneles_externos = []         # dashboards abiertos en ventana aparte
        self.title("Custodia con valet · Gestión de estacionamientos")
        self.geometry("1280x780")
        self.minsize(1000, 650)
        try:
            self.state("zoomed")           # maximizada en Windows
        except tk.TclError:
            pass
        self._estilos()

        cabecera = ttk.Frame(self, padding=(14, 10))
        cabecera.pack(fill="x")
        ttk.Label(cabecera, text="Custodia con valet", style="Titulo.TLabel").pack(side="left")
        ttk.Button(cabecera, text="+30 min", command=lambda: self.avanzar(30)).pack(side="right")
        ttk.Button(cabecera, text="+15 min", command=lambda: self.avanzar(15)).pack(side="right", padx=4)
        self.reloj = tk.StringVar()
        ttk.Label(cabecera, textvariable=self.reloj, style="Reloj.TLabel").pack(side="right", padx=10)

        self.pestanas = ttk.Notebook(self)
        self.pestanas.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        for clase, nombre in [(PestanaDashboard, "Dashboard"), (PestanaPropietario, "Propietario"),
                              (PestanaCliente, "Cliente"), (PestanaAdmin, "Operador"),
                              (PestanaReloj, "Reloj")]:
            self.pestanas.add(clase(self.pestanas, self), text=f"   {nombre}   ")
        self.pestanas.bind("<<NotebookTabChanged>>", lambda e: self.refrescar())
        self.refrescar()

    def _estilos(self):
        estilo = ttk.Style(self)
        if "vista" in estilo.theme_names():
            estilo.theme_use("vista")
        elif "clam" in estilo.theme_names():
            estilo.theme_use("clam")
        self.option_add("*Font", FUENTE)
        estilo.configure(".", font=FUENTE)
        estilo.configure("Titulo.TLabel", font=("Segoe UI Semibold", 16))
        estilo.configure("Sub.TLabel", font=("Segoe UI", 11), foreground="#555555")
        estilo.configure("Reloj.TLabel", font=("Segoe UI Semibold", 11), foreground="#1d4ed8")
        estilo.configure("RelojGrande.TLabel", font=("Segoe UI Semibold", 20), foreground="#1d4ed8")
        estilo.configure("Seccion.TLabel", font=("Segoe UI Semibold", 12))
        estilo.configure("Sub2.TLabel", font=("Segoe UI Semibold", 10), foreground="#333333")
        estilo.configure("Nota.TLabel", foreground="#666666")
        estilo.configure("Info.TLabel", foreground="#1e3a8a")
        estilo.configure("Ayuda.TLabel", foreground="#2563eb", font=("Segoe UI", 10))
        estilo.configure("Alerta.TLabel", foreground="#b91c1c", font=("Segoe UI Semibold", 10))
        estilo.configure("Treeview", rowheight=24)
        estilo.configure("Treeview.Heading", font=("Segoe UI Semibold", 10))

    # ---------------------------------------------------------------- comunes
    def refrescar(self):
        """Actualiza el reloj y la pestaña visible (las demás se actualizan al abrirlas)."""
        tipo = " · simulado" if self.s.reloj.es_simulado else ""
        self.reloj.set(f"{mostrar_momento(self.s.ahora())}{tipo}")
        if self.pestanas.select():
            self.nametowidget(self.pestanas.select()).refrescar()
        for panel in list(self.paneles_externos):     # el dashboard aparte se mantiene al día
            if panel.winfo_exists():
                panel.refrescar()
            else:
                self.paneles_externos.remove(panel)

    def abrir_dashboard(self):
        """Abre el dashboard en otra ventana, para operar en la principal y ver
        cómo cambian los KPI y los gráficos al mismo tiempo."""
        ventana = tk.Toplevel(self)
        ventana.title("Dashboard · Custodia con valet")
        ventana.geometry("1250x820")
        panel = PanelDashboard(ventana, self)
        panel.pack(fill="both", expand=True, padx=10, pady=10)
        self.paneles_externos.append(panel)
        ventana.protocol("WM_DELETE_WINDOW", lambda: self._cerrar_dashboard(ventana, panel))
        panel.refrescar()

    def _cerrar_dashboard(self, ventana, panel):
        if panel in self.paneles_externos:
            self.paneles_externos.remove(panel)
        ventana.destroy()

    def ejecutar(self, accion):
        """Corre una acción del usuario. Si el sistema la rechaza por una regla de
        negocio, muestra el motivo; si termina bien, refresca y muestra el resultado."""
        try:
            mensaje = accion()
        except FaltaSeleccion as e:
            messagebox.showinfo("Falta una selección", str(e), parent=self)
            return
        except ErrorNegocio as e:
            messagebox.showwarning("No se pudo realizar", str(e), parent=self)
            return
        except ValueError as e:
            messagebox.showerror("Dato inválido", str(e), parent=self)
            return
        self.refrescar()
        if mensaje:
            messagebox.showinfo("Operación realizada", mensaje, parent=self)

    def avanzar(self, minutos):
        self.s.reloj.avanzar(minutos)
        self.refrescar()

    def reiniciar_demo(self):
        momento = mostrar_momento(sistema_demo_inicio(self.s))
        if not messagebox.askyesno("Reiniciar demo", f"Los datos y el reloj vuelven al {momento}.\n"
                                   "Se descarta lo registrado durante la demo. ¿Continuar?", parent=self):
            return
        self.s.reiniciar_demo()
        for panel in [self.nametowidget(self.pestanas.tabs()[0]).panel] + self.paneles_externos:
            panel.olvidar_cambios()                      # sin flechas ▲▼ respecto de antes del reinicio
        self.refrescar()

    def fecha(self, texto):
        return leer_fecha(texto, self.s.hoy())

    def hora(self, texto):
        if texto.strip().lower() == "ahora":
            return bloque_de(self.s.ahora())
        return hora_a_bloque(texto)

    def celda(self, espacio_id, fecha, b):
        """Estado de un espacio en un bloque, en el formato que dibuja Grilla."""
        pool = self.s.pool
        lugar = f"{espacio_id} · {mostrar_fecha(fecha)} {texto_rango(b, b + 1)}"
        if pool.bloqueado(espacio_id, fecha, b):
            return ("bloqueado", "", f"{lugar}: recuperado por el dueño")
        ocupante = pool.ocupante(espacio_id, fecha, b)
        if ocupante:
            r = self.s.buscar_reserva(ocupante)
            return ("ocupado", ocupante, f"{lugar}: {r.patente} · reserva {r.id} · "
                                         f"{comun.estado(r.estado).lower()}")
        if pool.disponible(espacio_id, fecha, b):
            return ("libre", "", f"{lugar}: libre")
        return ("nocedido", "", f"{lugar}: no cedido")

    @staticmethod
    def texto_traslados(traslados):
        if not traslados:
            return ["No había vehículos que mover."]
        lineas = ["Vehículos trasladados:"]
        for t in traslados:
            destino = ", ".join(("playa vecina" if e == config.ESPACIO_RESPALDO else e) + f" {texto_rango(a, b)}"
                                for e, a, b in t["plan"])
            tipo = comun.como_llego(t["tipo"]).lower()
            lineas.append(f"• {t['reserva'].patente}: {tipo} desde {bloque_a_hora(t['desde'])} → {destino}")
        return lineas


def sistema_demo_inicio(s):
    return demo.momento_inicio(s.carpeta)


def main():
    sin_datos = not os.path.exists(os.path.join(CARPETA_DATOS, "espacios.csv"))
    if ("--reiniciar" in sys.argv or sin_datos) and demo.hay_demo(CARPETA_DATOS):
        # --reiniciar, o copia recién clonada: git guarda solo datos/inicio_demo/
        demo.restaurar(CARPETA_DATOS)
    if not os.path.exists(os.path.join(CARPETA_DATOS, "espacios.csv")):
        raiz = tk.Tk()
        raiz.withdraw()
        generar = messagebox.askyesno("Sin datos", "No hay datos en la carpeta datos/.\n"
                                      "¿Generar los datos de demostración ahora?")
        raiz.destroy()
        if not generar:
            return
        import generar_datos_demo
        generar_datos_demo.main(confirmar=False)
    Aplicacion(Sistema(CARPETA_DATOS)).mainloop()


if __name__ == "__main__":
    main()
