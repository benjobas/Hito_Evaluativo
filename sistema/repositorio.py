"""Persistencia en archivos CSV, uno por entidad (RT03 y RT04).

Los CSV funcionan como un modelo relacional sencillo: cada fila tiene una
clave primaria (`id`) y las relaciones se expresan con claves foráneas
(`cliente_id`, `espacio_id`, `reserva_id`...). La integridad se valida en la
capa de servicios, antes de escribir.

Al iniciar se leen todos los CSV a listas en memoria; después de cada
operación exitosa se vuelven a escribir.
"""
import csv
import os
import time

from .modelo import (Abono, Cliente, Espacio, Evento, Excepcion, Plantilla, Propietario,
                     Reserva, Segmento, SolicitudRechazada)


class Repositorio:
    def __init__(self, carpeta):
        self.carpeta = carpeta
        os.makedirs(carpeta, exist_ok=True)
        self.propietarios = self._leer("propietarios.csv", Propietario)
        self.espacios = self._leer("espacios.csv", Espacio)
        self.clientes = self._leer("clientes.csv", Cliente)
        self.plantillas = self._leer("plantillas.csv", Plantilla)
        self.excepciones = self._leer("excepciones.csv", Excepcion)
        self.reservas = self._leer("reservas.csv", Reserva)
        self.asignaciones = self._leer("asignaciones.csv", Segmento)
        self.abonos = self._leer("abonos.csv", Abono)
        self.eventos = self._leer("eventos.csv", Evento)
        self.solicitudes_rechazadas = self._leer("solicitudes_rechazadas.csv", SolicitudRechazada)

    # ------------------------------------------------------------- lectura
    def _leer(self, archivo, clase):
        ruta = os.path.join(self.carpeta, archivo)
        registros = []
        if os.path.exists(ruta):
            # utf-8-sig: Excel abre bien los acentos y la lectura ignora la marca BOM
            with open(ruta, newline="", encoding="utf-8-sig") as f:
                for fila in csv.DictReader(f):
                    registros.append(clase.desde_fila(fila))
        return registros

    # ------------------------------------------------------------ escritura
    def guardar(self):
        self._escribir("propietarios.csv", Propietario, self.propietarios)
        self._escribir("espacios.csv", Espacio, self.espacios)
        self._escribir("clientes.csv", Cliente, self.clientes)
        self._escribir("plantillas.csv", Plantilla, self.plantillas)
        self._escribir("excepciones.csv", Excepcion, self.excepciones)
        self._escribir("reservas.csv", Reserva, self.reservas)
        self._escribir("asignaciones.csv", Segmento, self.asignaciones)
        self._escribir("abonos.csv", Abono, self.abonos)
        self._escribir("eventos.csv", Evento, self.eventos)
        self._escribir("solicitudes_rechazadas.csv", SolicitudRechazada, self.solicitudes_rechazadas)

    def _escribir(self, archivo, clase, registros):
        """Escribe primero un archivo temporal y luego lo renombra: si el
        programa se corta a la mitad, el CSV anterior queda intacto."""
        ruta = os.path.join(self.carpeta, archivo)
        temporal = ruta + ".tmp"
        with open(temporal, "w", newline="", encoding="utf-8-sig") as f:
            escritor = csv.DictWriter(f, fieldnames=clase.COLUMNAS)
            escritor.writeheader()
            for registro in registros:
                escritor.writerow(registro.a_fila())
        self._reemplazar(temporal, ruta)

    @staticmethod
    def _reemplazar(temporal, destino):
        """En Windows un antivirus o el indexador pueden retener el archivo un
        instante; se reintenta unas veces antes de dar el error por definitivo."""
        for intento in range(20):
            try:
                os.replace(temporal, destino)
                return
            except PermissionError:
                if intento == 19:
                    raise
                time.sleep(0.05)

    # ---------------------------------------------------------- utilidades
    @staticmethod
    def nuevo_id(registros, prefijo, ancho=4):
        """Siguiente id correlativo: R0001, R0002...
        Funciona porque nunca se borran filas: una reserva cancelada sigue en
        el archivo con estado CANCELADA, así que el largo de la lista solo crece."""
        return f"{prefijo}{len(registros) + 1:0{ancho}d}"

    @staticmethod
    def buscar(registros, identificador):
        identificador = identificador.strip().upper()
        for registro in registros:
            if registro.id.upper() == identificador:
                return registro
        return None
