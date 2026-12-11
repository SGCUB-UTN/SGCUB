from django.urls import path

from .views import backup_restore, backup_run, backup_status, configuracion_general, guardar_configuracion, historial_configuracion

urlpatterns = [
    path("", configuracion_general, name="configuracion-general"),
    path("guardar/", guardar_configuracion, name="configuracion-guardar"),
    path("historial/", historial_configuracion, name="historial-configuracion"),
    path("backup/", backup_status, name="configuracion-backup"),
    path("backup/ejecutar/", backup_run, name="configuracion-backup-ejecutar"),
    path("backup/restaurar/", backup_restore, name="configuracion-backup-restaurar"),
]
