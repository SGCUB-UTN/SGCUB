import logging
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.db import connection as db_connection
from django.db import connections, transaction
from django.utils import timezone

from finanzas.models import OrigenEjecucionChoices

from .models import ConfiguracionGeneral, EjecucionBackup

logger = logging.getLogger(__name__)

BACKUP_TASK = "configuracion.tasks.run_backup_task"
BACKUP_SUBFOLDER = "SGCUB"
DUMP_PREFIX = "sgcub_"
DUMP_RETENTION = timedelta(days=30)
DUMP_TIMEOUT_SECONDS = 300
RESTORE_TIMEOUT_SECONDS = 600
STALE_BACKUP_TIMEOUT = timedelta(hours=2)
MTIME_TOLERANCE_SECONDS = 2
PGDMP_HEADER = b"PGDMP"


class BackupError(Exception):
    pass


class BackupFolderError(BackupError):
    pass


class BackupInProgress(Exception):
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


def pg_executable(tool, database):
    if database["ENGINE"] != "django.db.backends.postgresql":
        raise BackupError("El backup solo funciona con la base de datos PostgreSQL.")
    executable = str(Path(settings.PG_BIN) / tool) if settings.PG_BIN else tool
    env = {**os.environ, "PGPASSWORD": str(database["PASSWORD"])}
    base_args = [
        executable,
        "-h", str(database["HOST"]),
        "-p", str(database["PORT"]),
        "-U", str(database["USER"]),
    ]
    return base_args, env


def pg_dump_command(database, target):
    base_args, env = pg_executable("pg_dump", database)
    return [*base_args, "-F", "c", "-f", str(target), str(database["NAME"])], env


def pg_restore_command(database, source):
    if database["ENGINE"] != "django.db.backends.postgresql":
        raise BackupError("El backup solo funciona con la base de datos PostgreSQL.")
    executable = str(Path(settings.PG_BIN) / "pg_restore") if settings.PG_BIN else "pg_restore"
    return [
        executable,
        "--clean",
        "--if-exists",
        "--no-owner",
        "--no-acl",
        "-f", "-",
        str(source),
    ]


def psql_command(database):
    base_args, env = pg_executable("psql", database)
    return [*base_args, "-q", "-v", "ON_ERROR_STOP=1", "-d", str(database["NAME"])], env


def dump_database(target):
    partial = target.with_name(f"{target.name}.parcial")
    command, env = pg_dump_command(settings.DATABASES["default"], partial)
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=DUMP_TIMEOUT_SECONDS)
    except FileNotFoundError:
        raise BackupError("No se encontró pg_dump. Revisá la variable PG_BIN del archivo .env.") from None
    except subprocess.TimeoutExpired:
        partial.unlink(missing_ok=True)
        raise BackupError("pg_dump tardó demasiado y se canceló.") from None
    if result.returncode != 0:
        partial.unlink(missing_ok=True)
        detail = (result.stderr or "").strip() or f"código {result.returncode}"
        raise BackupError(f"pg_dump falló: {detail}")
    partial.replace(target)
    return target.stat().st_size


def remove_old_dumps(folder, now):
    limit = (now - DUMP_RETENTION).timestamp()
    for dump in folder.glob(f"{DUMP_PREFIX}*.dump"):
        if dump.stat().st_mtime < limit:
            dump.unlink()


def is_same_file(source, target):
    if not target.is_file():
        return False
    source_stat, target_stat = source.stat(), target.stat()
    return (
        source_stat.st_size == target_stat.st_size
        and abs(source_stat.st_mtime - target_stat.st_mtime) <= MTIME_TOLERANCE_SECONDS
    )


def mirror_folder(source, target):
    target.mkdir(parents=True, exist_ok=True)
    copied = removed = 0
    source_files = set()
    if source.is_dir():
        for path in source.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(source)
            source_files.add(relative)
            destination = target / relative
            if is_same_file(path, destination):
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            copied += 1
    for path in sorted(target.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        relative = path.relative_to(target)
        if path.is_file() and relative not in source_files:
            path.unlink()
            removed += 1
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    return copied, removed


def mark_stale_backups_as_failed():
    EjecucionBackup.objects.filter(
        exitosa__isnull=True,
        fecha_inicio__lt=timezone.now() - STALE_BACKUP_TIMEOUT,
    ).update(exitosa=False, fecha_fin=timezone.now(), error="El backup se interrumpió antes de terminar.")


def start_backup(origin=OrigenEjecucionChoices.AUTOMATICA, user=None):
    mark_stale_backups_as_failed()
    with transaction.atomic():
        if EjecucionBackup.objects.select_for_update().filter(exitosa__isnull=True).exists():
            raise BackupInProgress()
        return EjecucionBackup.objects.create(origen=origin, usuario=user, ruta=ConfiguracionGeneral.load().ruta_backup)


def write_backup(execution):
    if not execution.ruta:
        raise BackupError("No hay una carpeta de backup configurada.")
    root = Path(validate_backup_folder(execution.ruta)) / BACKUP_SUBFOLDER
    database_folder = root / "db"
    database_folder.mkdir(parents=True, exist_ok=True)
    now = timezone.localtime()
    target = database_folder / f"{DUMP_PREFIX}{now:%Y-%m-%d_%H-%M-%S}.dump"
    execution.tamano = dump_database(target)
    execution.archivo = str(target)
    remove_old_dumps(database_folder, now)
    execution.documentos_copiados, execution.documentos_eliminados = mirror_folder(
        Path(settings.MEDIA_ROOT), root / "documentacion",
    )


def run_backup(execution):
    try:
        write_backup(execution)
    except BackupError as error:
        execution.exitosa, execution.error = False, str(error)
    except OSError as error:
        execution.exitosa, execution.error = False, f"No se pudo escribir el backup: {error}"
    except Exception as error:
        logger.exception("Error inesperado al generar el backup")
        execution.exitosa, execution.error = False, f"Error inesperado: {error}"
    else:
        execution.exitosa = True
    execution.fecha_fin = timezone.now()
    execution.save()
    return execution


def serialize_execution(execution):
    if execution is None:
        return None
    return {
        "id": execution.pk,
        "started_at": execution.fecha_inicio,
        "finished_at": execution.fecha_fin,
        "origin": execution.origen,
        "user": (execution.usuario.get_full_name() or execution.usuario.username) if execution.usuario else None,
        "successful": execution.exitosa,
        "folder": execution.ruta,
        "file": execution.archivo,
        "size": execution.tamano,
        "documents_copied": execution.documentos_copiados,
        "documents_removed": execution.documentos_eliminados,
        "error": execution.error,
    }


def list_available_dumps(folder_path):
    if not folder_path:
        return [], False
    try:
        root = Path(folder_path) / BACKUP_SUBFOLDER
        db_folder = root / "db"
        if not db_folder.is_dir():
            return [], (root / "documentacion").is_dir()
        tz = timezone.get_current_timezone()
        dumps = []
        for path in db_folder.glob("*.dump"):
            if not path.is_file():
                continue
            stat = path.stat()
            dumps.append({
                "filename": path.name,
                "size": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=tz),
            })
        dumps.sort(key=lambda item: item["modified_at"], reverse=True)
        return dumps, (root / "documentacion").is_dir()
    except OSError:
        return [], False


def validate_dump_file(dump_path):
    if not dump_path.is_file() or dump_path.stat().st_size == 0:
        raise BackupError("El archivo de backup está vacío o no existe.")
    with dump_path.open("rb") as handle:
        if handle.read(len(PGDMP_HEADER)) != PGDMP_HEADER:
            raise BackupError("El archivo no es un backup válido de PostgreSQL (.dump).")


def terminate_other_db_connections(database_name):
    if db_connection.vendor != "postgresql":
        return
    try:
        with db_connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                [database_name],
            )
    except Exception:
        logger.warning("No se pudieron cerrar todas las conexiones activas antes de restaurar", exc_info=True)
    finally:
        connections.close_all()


def restore_database(dump_path):
    database = settings.DATABASES["default"]
    restore_cmd = pg_restore_command(database, dump_path)
    psql_cmd, env = psql_command(database)
    terminate_other_db_connections(database["NAME"])
    try:
        restore_proc = subprocess.Popen(restore_cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        psql_proc = subprocess.Popen(
            psql_cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
    except FileNotFoundError:
        raise BackupError("No se encontró pg_restore o psql. Revisá la variable PG_BIN del archivo .env.") from None

    try:
        try:
            for line in restore_proc.stdout:
                # pg_restore >= 17 emite SET transaction_timeout = 0, rechazado por PostgreSQL 15
                if line.lstrip().startswith(b"SET transaction_timeout ="):
                    continue
                psql_proc.stdin.write(line)
        except BrokenPipeError:
            pass
        finally:
            restore_proc.stdout.close()
            try:
                psql_proc.stdin.close()
            except BrokenPipeError:
                pass

        psql_err = psql_proc.stderr.read()
        psql_code = psql_proc.wait(timeout=RESTORE_TIMEOUT_SECONDS)
        restore_err = restore_proc.stderr.read()
        restore_code = restore_proc.wait(timeout=RESTORE_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        restore_proc.kill()
        psql_proc.kill()
        raise BackupError("pg_restore tardó demasiado y se canceló.") from None

    if restore_code != 0:
        detail = restore_err.decode("utf-8", errors="replace").strip() or f"código {restore_code}"
        raise BackupError(f"pg_restore falló: {detail}")
    if psql_code != 0:
        detail = psql_err.decode("utf-8", errors="replace").strip() or f"código {psql_code}"
        raise BackupError(f"pg_restore falló: {detail}")


def _write_uploaded_dump(uploaded_file):
    with tempfile.NamedTemporaryFile(prefix="sgcub-restore-", suffix=".dump", delete=False) as tmp:
        for chunk in uploaded_file.chunks():
            tmp.write(chunk)
        return Path(tmp.name)


def restore_backup(uploaded_file=None, filename="", restore_documents=False):
    mark_stale_backups_as_failed()
    if EjecucionBackup.objects.filter(exitosa__isnull=True).exists():
        raise BackupInProgress()

    temp_path = None
    docs_folder = None
    try:
        if uploaded_file is not None:
            temp_path = _write_uploaded_dump(uploaded_file)
            dump_path = temp_path
            restore_documents = False
        else:
            folder = ConfiguracionGeneral.load().ruta_backup
            if not folder:
                raise BackupError("No hay una carpeta de backup configurada.")
            clean_name = Path(filename or "").name
            if not clean_name or clean_name != filename or not clean_name.endswith(".dump"):
                raise BackupError("Elegí un archivo .dump válido.")
            root = Path(folder) / BACKUP_SUBFOLDER
            dump_path = root / "db" / clean_name
            if not dump_path.is_file():
                raise BackupError("No se encontró el archivo de backup seleccionado.")
            docs_folder = root / "documentacion"

        validate_dump_file(dump_path)
        logger.info("Iniciando restauración de base de datos desde %s", dump_path.name)
        restore_database(dump_path)
        call_command("migrate", interactive=False, verbosity=0)

        copied = removed = 0
        if restore_documents and docs_folder is not None and docs_folder.is_dir():
            copied, removed = mirror_folder(docs_folder, Path(settings.MEDIA_ROOT))
        logger.info("Restauración completada (documentos copiados=%s, eliminados=%s)", copied, removed)
        return {
            "detail": "Backup restaurado correctamente.",
            "documents_copied": copied,
            "documents_removed": removed,
        }
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def backup_overview():
    mark_stale_backups_as_failed()
    folder = ConfiguracionGeneral.load().ruta_backup
    dumps, has_docs = list_available_dumps(folder)
    executions = EjecucionBackup.objects.select_related("usuario")
    return {
        "folder": folder,
        "in_progress": executions.filter(exitosa__isnull=True).exists(),
        "last_execution": serialize_execution(executions.exclude(exitosa__isnull=True).first()),
        "last_success": serialize_execution(executions.filter(exitosa=True).first()),
        "available_dumps": dumps,
        "has_documentation_backup": has_docs,
    }
