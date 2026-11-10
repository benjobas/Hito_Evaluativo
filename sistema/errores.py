"""Excepciones propias del sistema."""


class ErrorNegocio(Exception):
    """Operación rechazada porque viola una regla de negocio.

    `codigo` identifica la regla (por ejemplo SIN_CAPACIDAD o ANTICIPACION) y
    permite registrar el motivo del rechazo de forma estructurada.
    """

    def __init__(self, mensaje, codigo="REGLA"):
        super().__init__(mensaje)
        self.codigo = codigo
