from django.core.management.base import BaseCommand, CommandError

from configuracion.backup import BackupInProgress, run_backup, start_backup


class Command(BaseCommand):
    help = "Genera un backup de la base de datos y de la documentación en la carpeta configurada."

    def handle(self, *args, **options):
        try:
            execution = start_backup()
        except BackupInProgress:
            raise CommandError("Ya hay un backup en curso.") from None
        execution = run_backup(execution)
        if not execution.exitosa:
            raise CommandError(execution.error)
        self.stdout.write(self.style.SUCCESS(f"Backup generado: {execution.archivo}"))
