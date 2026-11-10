"""El pool de estacionamientos: disponibilidad, ocupación y capacidad.

Conceptos de la Entrega 1:
  D_it  disponible(i, fecha, t): el propietario cedió el espacio i en el bloque t
        (plantilla semanal + excepciones; manda la excepción más reciente).
  d(t)  capacidad(fecha, t): cantidad de espacios disponibles en el bloque.
  a(t)  demanda(fecha, t): reservas activas que cubren el bloque.

Lema de factibilidad: si el operador puede trasladar vehículos, un conjunto
de reservas es realizable si y solo si a(t) <= d(t) en cada bloque. Por eso la
aceptación de una reserva se decide contra el total del pool y no contra un
espacio individual.

Esta clase solo consulta: no modifica datos.
"""
from .modelo import Excepcion
from .tiempo import bloque_de


class Pool:
    def __init__(self, repo):
        self.repo = repo

    # ------------------------------------------------------------ espacios
    def espacio(self, espacio_id):
        return self.repo.buscar(self.repo.espacios, espacio_id)

    def ids_espacios(self):
        """Ids de los espacios activos, en orden."""
        ids = []
        for espacio in self.repo.espacios:
            if espacio.activo:
                ids.append(espacio.id)
        ids.sort()
        return ids

    def plantillas_de(self, espacio_id):
        return [p for p in self.repo.plantillas if p.espacio_id == espacio_id]

    # ------------------------------------------------------- disponibilidad
    def ultima_excepcion(self, espacio_id, fecha, bloque):
        """La excepción más reciente que cubre el bloque, o None.
        Las excepciones están en orden de creación, así que basta quedarse
        con la última que coincida."""
        vigente = None
        for excepcion in self.repo.excepciones:
            if excepcion.cubre(espacio_id, fecha, bloque):
                vigente = excepcion
        return vigente

    def en_plantilla(self, espacio_id, fecha, bloque):
        for plantilla in self.repo.plantillas:
            if plantilla.espacio_id == espacio_id and plantilla.aplica(fecha, bloque):
                return True
        return False

    def disponible(self, espacio_id, fecha, bloque):
        """D_it: el propietario cedió el espacio en ese bloque y no lo bloqueó."""
        espacio = self.espacio(espacio_id)
        if espacio is None or not espacio.activo:
            return False
        excepcion = self.ultima_excepcion(espacio_id, fecha, bloque)
        if excepcion is not None:
            return excepcion.tipo == Excepcion.LIBERAR
        return self.en_plantilla(espacio_id, fecha, bloque)

    def bloqueado(self, espacio_id, fecha, bloque):
        excepcion = self.ultima_excepcion(espacio_id, fecha, bloque)
        return excepcion is not None and excepcion.tipo == Excepcion.BLOQUEAR

    # ------------------------------------------------------------ ocupación
    def segmentos_dia(self, fecha_iso):
        """Segmentos vigentes de una fecha."""
        return [s for s in self.repo.asignaciones if s.vigente and s.fecha == fecha_iso]

    def segmentos_de(self, reserva):
        """Segmentos vigentes de una reserva, ordenados por hora."""
        segmentos = [s for s in self.repo.asignaciones
                     if s.vigente and s.reserva_id == reserva.id]
        segmentos.sort(key=lambda s: s.inicio)
        return segmentos

    def ocupante(self, espacio_id, fecha, bloque, ignorar=None):
        """Id de la reserva cuyo vehículo ocupa el espacio en ese bloque, o None.
        `ignorar` permite excluir a la reserva que se está planificando."""
        for s in self.repo.asignaciones:
            if (s.vigente and s.espacio_id == espacio_id and s.fecha == fecha.isoformat()
                    and s.inicio <= bloque < s.fin and s.reserva_id != ignorar):
                return s.reserva_id
        return None

    def libre(self, espacio_id, fecha, bloque, ignorar=None):
        """Disponible y sin vehículo: se puede colocar uno aquí (RN02 y RN03)."""
        if not self.disponible(espacio_id, fecha, bloque):
            return False
        return self.ocupante(espacio_id, fecha, bloque, ignorar) is None

    def espacio_en(self, reserva, bloque):
        """Espacio donde está el vehículo de la reserva en ese bloque."""
        for s in self.segmentos_de(reserva):
            if s.inicio <= bloque < s.fin:
                return s.espacio_id
        return None

    def rangos_sin_asignar(self, reserva):
        """Períodos [(inicio, fin), ...] de la reserva que aún no tienen espacio.
        Ejemplo: reserva 09:00-13:00 con espacio solo de 10:00 a 12:00
        -> [(09:00, 10:00), (12:00, 13:00)] expresado en bloques."""
        cubiertos = set()
        for s in self.segmentos_de(reserva):
            for b in range(s.inicio, s.fin):
                cubiertos.add(b)
        rangos = []
        inicio_rango = None
        for b in range(reserva.inicio, reserva.fin):
            if b not in cubiertos and inicio_rango is None:
                inicio_rango = b                       # empieza un hueco
            elif b in cubiertos and inicio_rango is not None:
                rangos.append((inicio_rango, b))       # termina un hueco
                inicio_rango = None
        if inicio_rango is not None:
            rangos.append((inicio_rango, reserva.fin))
        return rangos

    # ------------------------------------------------------------- totales
    def reservas_dia(self, fecha_iso):
        return [r for r in self.repo.reservas if r.fecha == fecha_iso]

    def capacidad(self, fecha, bloque):
        """d(t): espacios disponibles en el bloque."""
        total = 0
        for espacio_id in self.ids_espacios():
            if self.disponible(espacio_id, fecha, bloque):
                total += 1
        return total

    def demanda(self, fecha, bloque, ignorar=None):
        """a(t): reservas activas que cubren el bloque, tengan espacio o no."""
        total = 0
        for r in self.reservas_dia(fecha.isoformat()):
            if r.esta_activa() and r.cubre(bloque) and r.id != ignorar:
                total += 1
        return total

    def bloques_sin_capacidad(self, fecha, inicio, fin, colchon, ignorar=None):
        """Bloques donde una reserva más rompería la regla a(t) + 1 <= d(t) - beta.
        Devuelve [(bloque, d, a), ...]; lista vacía = hay cupo."""
        faltantes = []
        for b in range(inicio, fin):
            d = self.capacidad(fecha, b)
            a = self.demanda(fecha, b, ignorar)
            if a + 1 > d - colchon:
                faltantes.append((b, d, a))
        return faltantes

    def estado_espacio(self, espacio_id, momento):
        """Estado del espacio en un momento: lo que vería el conserje."""
        fecha, bloque = momento.date(), bloque_de(momento)
        espacio = self.espacio(espacio_id)
        if espacio is None or not espacio.activo:
            return "INACTIVO"
        if self.bloqueado(espacio_id, fecha, bloque):
            return "BLOQUEADO POR PROPIETARIO"
        ocupante = self.ocupante(espacio_id, fecha, bloque)
        if ocupante:
            return f"OCUPADO ({ocupante})"
        if self.disponible(espacio_id, fecha, bloque):
            return "LIBERADO (libre)"
        return "EN USO DEL PROPIETARIO"
