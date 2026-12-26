"""Lancement sûr des processus enfants d’Ia.

``python -m`` et ``python -c`` placent le dossier courant en tête de
``sys.path`` : un faux ``json.py`` ou ``argparse.py`` posé dans un projet
téléchargé serait alors exécuté. Ce lanceur retire cette entrée avant tout
import et désigne explicitement le paquet ``ia`` en cours d’utilisation.
"""

from __future__ import annotations

import sys
from pathlib import Path

PACKAGE_ROOT = str(Path(__file__).resolve().parent.parent)

_BOOTSTRAP = """\
import sys
if sys.path and sys.path[0] == "":
    del sys.path[0]
root = sys.argv.pop(1)
if root not in sys.path:
    sys.path.insert(0, root)
from {module} import main
raise SystemExit(main())
"""


def python_command(module: str, *arguments: str) -> list[str]:
    return [
        sys.executable,
        "-c",
        _BOOTSTRAP.format(module=module),
        PACKAGE_ROOT,
        *arguments,
    ]
