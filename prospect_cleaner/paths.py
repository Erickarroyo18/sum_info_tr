
import os
from pathlib import Path


def get_desktop_path() -> Path:
    """
    Obtiene una ruta probable del Escritorio del usuario actual.

    Considera el Escritorio tradicional y algunas ubicaciones
    habituales de OneDrive en Windows.
    """
    home = Path.home()

    candidates = [
        home / "Desktop",
        home / "OneDrive" / "Desktop",
    ]

    # OneDrive puede estar configurado en una ubicación distinta.
    for variable in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        value = os.environ.get(variable)
        if value:
            candidates.append(Path(value) / "Desktop")

    # Prioriza una carpeta de Escritorio que ya exista.
    for candidate in candidates:
        if candidate.is_dir():
            return candidate

    # Si todavía no existe, utiliza la ubicación convencional.
    return home / "Desktop"


# Carpeta principal de la aplicación para cada usuario.
APP_DIR = get_desktop_path() / "Prospect_Cleaner"

# Carpetas de entrada y salida.
INPUT_DIR = APP_DIR / "inputs"
OUTPUT_DIR = APP_DIR / "output"


def prepare_directories() -> None:
    """Crea las carpetas de trabajo si todavía no existen."""
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
