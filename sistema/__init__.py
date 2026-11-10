"""Sistema de custodia con valet sobre un pool de estacionamientos (Entrega 2)."""
from .errores import ErrorNegocio
from .nucleo import Sistema

__all__ = ["Sistema", "ErrorNegocio"]
