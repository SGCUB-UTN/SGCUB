from django.db import migrations, models

FULL_LEAVE = "JugadorBaja"
PARTIAL_LEAVE = "JugadorBajaParcial"


def relabel_partial_leaves(apps, schema_editor):
    Evento = apps.get_model("auditoria", "EventoAuditoria")
    Evento.objects.filter(accion=FULL_LEAVE, detalle__tipo_baja="parcial").update(accion=PARTIAL_LEAVE)


def restore_partial_leaves(apps, schema_editor):
    Evento = apps.get_model("auditoria", "EventoAuditoria")
    Evento.objects.filter(accion=PARTIAL_LEAVE).update(accion=FULL_LEAVE)


class Migration(migrations.Migration):

    dependencies = [
        ('auditoria', '0005_accion_cambio_de_categoria'),
    ]

    operations = [
        migrations.AlterField(
            model_name='eventoauditoria',
            name='accion',
            field=models.CharField(choices=[('CuotaCreada', 'Cuota creada'), ('CuotaReprogramada', 'Cuota reprogramada'), ('CuotaEliminada', 'Cuota eliminada'), ('RecargoAplicado', 'Recargo por mora aplicado'), ('CondonacionMora', 'Recargo por mora condonado'), ('DescuentoAsignado', 'Descuento asignado'), ('DescuentoModificado', 'Descuento modificado'), ('ItemAnulado', 'Concepto de cuota quitado'), ('BecaOtorgada', 'Beca otorgada'), ('BecaModificada', 'Beca modificada'), ('BecaCancelada', 'Beca cancelada'), ('BecaFinalizada', 'Beca finalizada'), ('ConfiguracionVersionada', 'Nueva versión de la configuración financiera'), ('ConfiguracionRevertida', 'Versión de la configuración financiera revertida'), ('ConfiguracionModificada', 'Configuración modificada'), ('CategoriaExencion', 'Exención de pago de categoría modificada'), ('CatalogoAlta', 'Alta en catálogo'), ('CatalogoModificado', 'Catálogo modificado'), ('CatalogoEliminado', 'Baja en catálogo'), ('PagoRegistrado', 'Pago de cuotas registrado'), ('PagoRevertido', 'Pago de cuotas revertido'), ('IngresoRegistrado', 'Ingreso registrado'), ('IngresoAnulado', 'Ingreso anulado'), ('NotaCreditoEmitida', 'Nota de crédito emitida'), ('DevolucionRegistrada', 'Devolución manual registrada'), ('DevolucionCancelada', 'Devolución cancelada'), ('SocioAlta', 'Alta de socio'), ('SocioBaja', 'Baja de socio'), ('SocioReactivado', 'Socio reactivado'), ('JugadorAlta', 'Alta de jugador'), ('JugadorBaja', 'Baja de jugador'), ('JugadorBajaParcial', 'Baja parcial de jugador'), ('JugadorReactivado', 'Jugador reactivado'), ('JugadorCategoria', 'Cambio de categoría'), ('DocenteAlta', 'Alta de docente'), ('DocenteBaja', 'Baja de docente'), ('DocenteReactivado', 'Docente reactivado')], max_length=40),
        ),
        migrations.RunPython(relabel_partial_leaves, restore_partial_leaves),
    ]
