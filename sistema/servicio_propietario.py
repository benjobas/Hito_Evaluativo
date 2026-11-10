"""Funcionalidades del propietario.

Obligatoria: liberar y bloquear su estacionamiento.
Propia:      definir su plantilla semanal recurrente de ausencias.
"""
from datetime import date, timedelta

from . import config
from .errores import ErrorNegocio
from .modelo import Excepcion, Plantilla
from .tiempo import (DIAS_CORTOS, VENTANA_FIN, VENTANA_INICIO, bloque_de, inicio_bloque,
                     momento_iso, texto_rango)


class ServicioPropietario:
    def __init__(self, sistema):
        self.s = sistema

    def espacio_de(self, propietario_id):
        propietario = self.s.buscar_propietario(propietario_id)
        espacio = self.s.pool.espacio(propietario.espacio_id)
        if espacio is None:
            raise ErrorNegocio(f"El propietario {propietario.id} no tiene espacio registrado.",
                               "NO_EXISTE")
        return espacio

    def _validar_periodo(self, fecha, inicio, fin):
        """Valida el período y, si es hoy, lo recorta al bloque en curso
        (no se puede liberar ni bloquear el pasado). Devuelve el inicio efectivo."""
        if inicio >= fin:
            raise ErrorNegocio("La hora de término debe ser posterior a la de inicio.",
                               "PERIODO_INVALIDO")
        ahora = self.s.ahora()
        if fecha < ahora.date():
            raise ErrorNegocio("No se pueden modificar días pasados.", "FECHA_PASADA")
        if fecha == ahora.date():
            bloque_actual = bloque_de(ahora)
            if fin <= bloque_actual:
                raise ErrorNegocio("Ese período ya terminó.", "FECHA_PASADA")
            inicio = max(inicio, bloque_actual)
        return inicio

    def _nueva_excepcion(self, espacio_id, fecha, inicio, fin, tipo, motivo, aviso_min):
        excepcion = Excepcion(
            id=self.s.repo.nuevo_id(self.s.repo.excepciones, "X"), espacio_id=espacio_id,
            fecha=fecha.isoformat(), inicio=inicio, fin=fin, tipo=tipo, motivo=motivo,
            aviso_min=aviso_min, creada_en=momento_iso(self.s.ahora()))
        self.s.repo.excepciones.append(excepcion)
        return excepcion

    # ===================================================== obligatoria: liberar
    def liberar(self, propietario_id, fecha, inicio, fin):
        """Excepción puntual: cede el espacio en un período de un día concreto."""
        espacio = self.espacio_de(propietario_id)
        if inicio < VENTANA_INICIO or fin > VENTANA_FIN:
            raise ErrorNegocio(f"Solo se puede liberar dentro de la ventana operativa "
                               f"{texto_rango(VENTANA_INICIO, VENTANA_FIN)}.", "FUERA_DE_VENTANA")
        inicio = self._validar_periodo(fecha, inicio, fin)

        bloques_nuevos = 0
        for b in range(inicio, fin):
            if not self.s.pool.disponible(espacio.id, fecha, b):
                bloques_nuevos += 1
        if bloques_nuevos == 0:
            raise ErrorNegocio("El espacio ya estaba liberado en todo ese período.", "SIN_CAMBIOS")

        self._nueva_excepcion(espacio.id, fecha, inicio, fin, Excepcion.LIBERAR,
                              "Liberación puntual", 0)
        self.s.registrar_evento("ESPACIO_LIBERADO", espacio_id=espacio.id, fecha=fecha.isoformat(),
                                inicio=inicio, fin=fin, motivo="EXCEPCION_PUNTUAL",
                                detalle=f"{bloques_nuevos} bloques nuevos cedidos al pool")
        self.s.guardar()
        return {"espacio": espacio.id, "inicio": inicio, "fin": fin, "bloques_nuevos": bloques_nuevos}

    # ==================================================== obligatoria: bloquear
    def bloquear(self, propietario_id, fecha, inicio, fin, motivo=""):
        """Recupera el espacio. La prioridad del propietario es absoluta (RN01):
        el bloqueo nunca se rechaza por haber una reserva; en su lugar el
        sistema traslada el vehículo afectado a otro espacio del pool."""
        espacio = self.espacio_de(propietario_id)
        inicio = self._validar_periodo(fecha, inicio, fin)

        habia_cedido = False
        for b in range(inicio, fin):
            if self.s.pool.disponible(espacio.id, fecha, b):
                habia_cedido = True
        if not habia_cedido:
            raise ErrorNegocio("El espacio no estaba liberado en ese período: "
                               "no hay nada que bloquear.", "SIN_CAMBIOS")

        segundos_de_aviso = (inicio_bloque(fecha, inicio) - self.s.ahora()).total_seconds()
        aviso_min = max(0, int(segundos_de_aviso // 60))
        motivo = motivo or "Uso del propietario"
        self._nueva_excepcion(espacio.id, fecha, inicio, fin, Excepcion.BLOQUEAR, motivo, aviso_min)
        self.s.registrar_evento("ESPACIO_BLOQUEADO", espacio_id=espacio.id, fecha=fecha.isoformat(),
                                inicio=inicio, fin=fin, motivo=motivo,
                                detalle=f"Aviso con {aviso_min} min de anticipación")

        traslados = self.s.reacomodar_espacio(espacio.id, fecha)     # contingencia
        alertas = self.s.revisar_desborde(fecha, inicio, fin)
        self.s.guardar()
        return {"espacio": espacio.id, "inicio": inicio, "fin": fin, "aviso_min": aviso_min,
                "traslados": traslados, "alertas": alertas}

    # ===================================== propia: plantilla semanal recurrente
    def plantilla_vigente(self, propietario_id, fecha):
        """Filas de plantilla activas que todavía rigen desde `fecha`."""
        espacio = self.espacio_de(propietario_id)
        filas = []
        for p in self.s.pool.plantillas_de(espacio.id):
            if p.activa and p.vigente_hasta >= fecha.isoformat():
                filas.append(p)
        filas.sort(key=lambda p: (p.vigente_desde, p.dia_semana))
        return filas

    def definir_plantilla(self, propietario_id, dias, inicio, fin, desde, hasta):
        """Reemplaza la plantilla semanal del espacio entre `desde` y `hasta`.

        Reglas:
          * es una declaración a futuro: rige desde mañana como mínimo;
          * solo dentro de la ventana operativa 07:30-21:00;
          * reemplaza la semana completa: los días no marcados quedan sin ceder;
          * si la nueva plantilla quita horas donde ya hay vehículos asignados,
            el sistema los reubica (prioridad del propietario) y alerta si el
            pool queda sin capacidad.
        """
        espacio = self.espacio_de(propietario_id)
        self._validar_plantilla(dias, inicio, fin, desde, hasta)
        dias = sorted(set(dias))
        self._recortar_plantillas_anteriores(espacio.id, desde, hasta)

        ahora_iso = momento_iso(self.s.ahora())
        for dia in dias:
            self.s.repo.plantillas.append(Plantilla(
                id=self.s.repo.nuevo_id(self.s.repo.plantillas, "PL"), espacio_id=espacio.id,
                dia_semana=dia, inicio=inicio, fin=fin, vigente_desde=desde.isoformat(),
                vigente_hasta=hasta.isoformat(), activa=True, creada_en=ahora_iso))

        horas_semana = len(dias) * (fin - inicio) / 2
        nombres_dias = ",".join(DIAS_CORTOS[d] for d in dias)
        self.s.registrar_evento("PLANTILLA_DEFINIDA", espacio_id=espacio.id, fecha=desde.isoformat(),
                                inicio=inicio, fin=fin, motivo="PLANTILLA_SEMANAL",
                                valor=round(horas_semana * config.PAGO_PROPIETARIO_HORA),
                                detalle=f"{nombres_dias} vigente {desde.isoformat()} "
                                        f"a {hasta.isoformat()}")
        traslados, alertas = self._efectos_en_reservas(espacio.id, desde, hasta)
        self.s.guardar()
        return {"espacio": espacio.id, "horas_semana": horas_semana,
                "pago_mensual_estimado": round(horas_semana * 52 / 12 * config.PAGO_PROPIETARIO_HORA),
                "traslados": traslados, "alertas": alertas}

    def _validar_plantilla(self, dias, inicio, fin, desde, hasta):
        if not dias:
            raise ErrorNegocio("Debe indicar al menos un día de la semana.", "PERIODO_INVALIDO")
        for d in dias:
            if d < 0 or d > 6:
                raise ErrorNegocio("Día de la semana inválido.", "PERIODO_INVALIDO")
        if inicio >= fin:
            raise ErrorNegocio("La hora de término debe ser posterior a la de inicio.",
                               "PERIODO_INVALIDO")
        if inicio < VENTANA_INICIO or fin > VENTANA_FIN:
            raise ErrorNegocio(f"La plantilla debe estar dentro de la ventana operativa "
                               f"{texto_rango(VENTANA_INICIO, VENTANA_FIN)}.", "FUERA_DE_VENTANA")
        if desde < self.s.hoy() + timedelta(days=1):
            raise ErrorNegocio("La plantilla rige a futuro: debe comenzar desde mañana. "
                               "Para hoy use liberar o bloquear.", "ANTICIPACION")
        if hasta < desde:
            raise ErrorNegocio("La fecha de término de la vigencia es anterior a la de inicio.",
                               "PERIODO_INVALIDO")

    def _recortar_plantillas_anteriores(self, espacio_id, desde, hasta):
        """Las filas anteriores dejan de regir en [desde, hasta]. Si una fila
        sigue después de `hasta`, ese tramo posterior se conserva como copia;
        así el historial de lo que rigió en el pasado no cambia."""
        iso_desde, iso_hasta = desde.isoformat(), hasta.isoformat()
        for p in self.s.pool.plantillas_de(espacio_id):
            se_superpone = p.activa and p.vigente_desde <= iso_hasta and p.vigente_hasta >= iso_desde
            if not se_superpone:
                continue
            if p.vigente_hasta > iso_hasta:
                self.s.repo.plantillas.append(Plantilla(
                    id=self.s.repo.nuevo_id(self.s.repo.plantillas, "PL"), espacio_id=p.espacio_id,
                    dia_semana=p.dia_semana, inicio=p.inicio, fin=p.fin,
                    vigente_desde=(hasta + timedelta(days=1)).isoformat(),
                    vigente_hasta=p.vigente_hasta, activa=True,
                    creada_en=momento_iso(self.s.ahora())))
            if p.vigente_desde < iso_desde:
                p.vigente_hasta = (desde - timedelta(days=1)).isoformat()
            else:
                p.activa = False

    def _efectos_en_reservas(self, espacio_id, desde, hasta):
        """Reubica los vehículos que quedaron en horas que ya no se ceden y
        revisa si algún día quedó con más reservas que espacios."""
        iso_desde, iso_hasta = desde.isoformat(), hasta.isoformat()
        fechas_con_vehiculos = set()
        for s in self.s.repo.asignaciones:
            if s.vigente and s.espacio_id == espacio_id and iso_desde <= s.fecha <= iso_hasta:
                fechas_con_vehiculos.add(s.fecha)
        traslados = []
        for f in sorted(fechas_con_vehiculos):
            traslados += self.s.reacomodar_espacio(espacio_id, date.fromisoformat(f))

        fechas_con_reservas = set()
        for r in self.s.repo.reservas:
            if r.esta_activa() and iso_desde <= r.fecha <= iso_hasta:
                fechas_con_reservas.add(r.fecha)
        alertas = []
        for f in sorted(fechas_con_reservas):
            for b, d, a in self.s.revisar_desborde(date.fromisoformat(f), VENTANA_INICIO, VENTANA_FIN):
                alertas.append((f, b, d, a))
        return traslados, alertas

    # ================================================================ consultas
    def resumen_mes(self, propietario_id, anio, mes):
        """Horas cedidas, horas con vehículo y pago del mes ($1.000 por hora cedida)."""
        espacio = self.espacio_de(propietario_id)
        bloques_cedidos = 0
        bloques_ocupados = 0
        dia = date(anio, mes, 1)
        while dia.month == mes:
            for b in range(48):
                if self.s.pool.disponible(espacio.id, dia, b):
                    bloques_cedidos += 1
            for s in self.s.pool.segmentos_dia(dia.isoformat()):
                if s.espacio_id == espacio.id:
                    bloques_ocupados += s.fin - s.inicio
            dia += timedelta(days=1)
        horas_cedidas = bloques_cedidos / 2
        return {"espacio": espacio.id, "horas_cedidas": horas_cedidas,
                "horas_ocupadas": bloques_ocupados / 2,
                "pago": round(horas_cedidas * config.PAGO_PROPIETARIO_HORA)}
