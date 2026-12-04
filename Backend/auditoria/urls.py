from django.urls import path

from .views import evento_detail, evento_list, historial, opciones

urlpatterns = [
    path("eventos/", evento_list, name="auditoria-eventos"),
    path("eventos/<int:pk>/", evento_detail, name="auditoria-evento-detail"),
    path("historial/", historial, name="auditoria-historial"),
    path("opciones/", opciones, name="auditoria-opciones"),
]
