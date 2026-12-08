"""Punto de entrada del prototipo.

Uso:
    python main.py              abre la consola con los datos de datos/
    python generar_datos_demo.py   regenera los datos de demostración
"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from consola import Consola          # noqa: E402
from sistema import Sistema, demo    # noqa: E402

CARPETA_DATOS = os.path.join(BASE, "datos")


def main():
    if not os.path.exists(os.path.join(CARPETA_DATOS, "espacios.csv")) and demo.hay_demo(CARPETA_DATOS):
        demo.restaurar(CARPETA_DATOS)    # copia recién clonada: git guarda solo datos/inicio_demo/
    if not os.path.exists(os.path.join(CARPETA_DATOS, "espacios.csv")):
        print("No hay datos en la carpeta datos/.")
        if input("¿Generar los datos de demostración ahora? (s/n): ").strip().lower() == "s":
            import generar_datos_demo
            generar_datos_demo.main(confirmar=False)
        else:
            print("Ejecute: python generar_datos_demo.py")
            return
    Consola(Sistema(CARPETA_DATOS)).ejecutar()


if __name__ == "__main__":
    main()
