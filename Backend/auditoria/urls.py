from django.urls import path

from .views import evento_detail, evento_list, evento_list_csv, evento_list_pdf, historial, opciones

urlpatterns = [
    path("eventos/", evento_list, name="auditoria-eventos"),
    path("eventos/pdf/", evento_list_pdf, name="auditoria-eventos-pdf"),
    path("eventos/csv/", evento_list_csv, name="auditoria-eventos-csv"),
    path("eventos/<int:pk>/", evento_detail, name="auditoria-evento-detail"),
    path("historial/", historial, name="auditoria-historial"),
    path("opciones/", opciones, name="auditoria-opciones"),
]
