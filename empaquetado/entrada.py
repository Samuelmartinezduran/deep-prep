"""Punto de entrada de la app empaquetada (PyInstaller): lo mismo que `py -m deepprep`."""

import logging
import sys

try:
    from deepprep.__main__ import main

    main()
except Exception:
    # Recién instalada (actualizador.ESTRENO): sin el aviso de PyInstaller, que la dejaría abierta esperando a que alguien lo
    # cerrara. Se cierra con error y quien la ha instalado vuelve a poner la de antes.
    if "--estrenar" not in sys.argv:
        raise
    logging.getLogger(__name__).exception("La versión recién instalada no arranca")
    sys.exit(1)
