"""Parámetros del modelo de negocio definidos en la Entrega 1.

Todos los valores están justificados en el informe de la primera entrega
(secciones 2, 5 y 7). Se concentran aquí para que una decisión de negocio se
cambie en un solo lugar y no quede repartida por el código.
"""

# --------------------------------------------------------------- tiempo
MINUTOS_BLOQUE = 30            # cada registro del dataset representa 30 min
VENTANA_INICIO = "07:30"       # ventana operativa del Producto B
VENTANA_FIN = "21:00"
ABONO_INICIO = "09:00"         # jornada comprometida del Producto A
ABONO_FIN = "18:00"

# ------------------------------------------------- política de oferta
BETA = 2                       # colchón de espacios que nunca se vende
THETA = 0.90                   # umbral de supervivencia para traslado preventivo
CUPOS_ABONO_MAX = 16           # N_A = min d(t) - beta = 18 - 2

# ---------------------------------------------------- reglas de negocio
ANTICIPACION_MIN_DIAS = 1          # Producto B: se solicita con un día de anticipación
CANCELACION_GRATIS_HORAS = 12      # cancelación sin costo hasta 12 h antes
PENALIZACION_CANCELACION = 0.50    # después, se cobra el 50 %
COBRO_NO_PRESENTACION = 0.50       # la no presentación se cobra al 50 %
TOLERANCIA_NO_PRESENTACION_MIN = 30
RECEPCION_ANTICIPADA_MIN = 30      # el valet recibe hasta 30 min antes del inicio
RECARGO_EXCESO = 0.50              # exceso de tiempo: +50 % por bloque iniciado
AVISO_REGRESO_MIN = 15             # aviso de regreso del propietario

# ------------------------------------------------------------- tarifas
CARGO_FIJO_SESION = 4000           # recepción + entrega del vehículo
TARIFA_B = {"punta": 3750, "valle": 2750, "extendido": 3150}   # $/hora
TARIFA_A = {"punta": 3000, "valle": 2200}                      # $/hora
DESCUENTO_ABONO = 0.15             # pago adelantado del Producto A

# ------------------------------------------------- distribución del ingreso
PAGO_PROPIETARIO_HORA = 1000       # el operador compra cada hora cedida
CANON_COMUNIDAD_MES = 800000       # fijo, a gastos comunes
NOMINA_VALET_MES = 3000000         # 3 valets + coordinador (Entrega 1, sección 6)
SEGURO_Y_OTROS_MES = 600000        # seguro de custodia, uniformes, insumos

# ------------------------------------------------------------- varios
ESPACIO_RESPALDO = "RESPALDO"      # convenio con playa vecina (desborde del pool)
