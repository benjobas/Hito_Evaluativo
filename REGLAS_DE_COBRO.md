# Reglas de cobro, pago y distribución del ingreso

Cómo calcula el prototipo cada valor. Los parámetros están en `sistema/config.py` y vienen del informe de la Entrega 1.

## 1. Cobro al cliente (`sistema/tarifas.py`)

Cada bloque de 30 min cuesta la mitad de la tarifa horaria de su franja.

| Franja | Horario | Producto B | Producto A |
|---|---|---:|---:|
| Punta | 08:00–09:59 y 17:00–19:59 | $3.750/h | $3.000/h |
| Valle | 10:00–16:59 | $2.750/h | $2.200/h |
| Extendido | 07:30–07:59 y 20:00–21:00 | $3.150/h | — |

- **Producto B:** $4.000 de cargo fijo + los bloques. Ejemplo 09:00–13:00: 4.000 + 3.750 + 8.250 = **$16.000**.
- **Producto A:** 09:00–18:00 = $21.400; con 15 % de descuento $18.190; + $4.000 = **$22.190 por día hábil**. El informe cita $443.800, que corresponde a un mes de 20 días.

| Situación | Producto B | Producto A (prepagado) |
|---|---|---|
| Cancela con 12 h o más | $0 | Día completo, sin devolución |
| Cancela con menos de 12 h | 50 % | Día completo, sin devolución |
| No se presenta | 50 % | Día completo, sin devolución |
| Retira antes | $4.000 + bloques usados | Día completo, sin devolución |
| Se excede | + tarifa B × 1,5 por bloque iniciado | Igual que B |

## 2. Pago al propietario

**Horas cedidas × $1.000**, se vendan o no. Si el propietario bloquea su espacio, esas horas no se pagan.

## 3. Distribución del ingreso (menú administrador, opción 10)

```
Margen del operador = ingreso − propietarios − canon ($800.000) − nómina y seguro ($3.600.000)
```

Con los supuestos del informe (4 semanas): ingreso $16.471.380; propietarios $6.912.000; comunidad $800.000; costos $3.600.000; margen $5.159.380 (31,3 %).

Para la Entrega 3, el ingreso se suma desde `reservas.csv` (`valor_cobrado`), no desde `eventos.csv`: ahí el abono aparece dos veces.

## 4. Fuera del alcance de la Entrega 2

- Compensación por incumplimiento (regla 7 del informe).
- Bonificación por aviso de regreso: el informe no fija el monto.
