import tempfile
from pathlib import Path

from django.conf import settings


class BackupFolderError(Exception):
    pass


def can_write(folder):
    try:
        with tempfile.TemporaryFile(dir=folder, prefix=".sgcub-prueba-"):
            pass
    except OSError:
        return False
    return True


def is_inside(path, root):
    return path == root or root in path.parents


def protected_folders():
    return [Path(settings.MEDIA_ROOT).resolve(), settings.BASE_DIR.parent.resolve()]


def validate_backup_folder(value):
    folder = Path(value)
    if not folder.is_absolute():
        raise BackupFolderError("Ingresá la ruta completa de la carpeta, por ejemplo C:\\backups-sgcub.")
    if not folder.is_dir():
        raise BackupFolderError(
            "La carpeta no existe o el sistema no puede acceder a ella. "
            "Si usás Google Drive, elegí una carpeta local sincronizada y no la unidad G:."
        )
    resolved = folder.resolve()
    if any(is_inside(resolved, root) or is_inside(root, resolved) for root in protected_folders()):
        raise BackupFolderError("Elegí una carpeta que no contenga ni esté dentro de la documentación o del sistema.")
    if not can_write(folder):
        raise BackupFolderError("El sistema no tiene permiso para escribir en esa carpeta.")
    return str(folder)
