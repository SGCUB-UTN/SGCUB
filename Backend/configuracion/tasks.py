from .backup import BackupError, BackupInProgress, run_backup, start_backup
from .models import EjecucionBackup


def run_backup_task(execution_id=None):
    if execution_id is None:
        try:
            execution = start_backup()
        except BackupInProgress:
            return {"backups_generados": 0, "detalle": "Ya había un backup en curso."}
    else:
        execution = EjecucionBackup.objects.get(pk=execution_id)
    execution = run_backup(execution)
    if not execution.exitosa:
        raise BackupError(execution.error)
    return {
        "backups_generados": 1,
        "archivo": execution.archivo,
        "tamano": execution.tamano,
        "documentos_copiados": execution.documentos_copiados,
        "documentos_eliminados": execution.documentos_eliminados,
    }
