from django.db import migrations, models

SIGNATURE = "\n\nComisión Directiva"
MESSAGE = (
    "¡Hola {nombre}!\n\nDesde el {club} te enviamos nuestros saludos en este día tan especial. "
    "Esperamos que disfrutes de un muy feliz cumpleaños rodeado de tus seres queridos.\n\n"
    "¡Muchas gracias por ser parte de nuestra familia!"
)


def drop_signature(apps, schema_editor):
    ConfiguracionGeneral = apps.get_model("configuracion", "ConfiguracionGeneral")
    ConfiguracionGeneral.objects.filter(mensaje_cumpleanos=MESSAGE + SIGNATURE).update(mensaje_cumpleanos=MESSAGE)


def restore_signature(apps, schema_editor):
    ConfiguracionGeneral = apps.get_model("configuracion", "ConfiguracionGeneral")
    ConfiguracionGeneral.objects.filter(mensaje_cumpleanos=MESSAGE).update(mensaje_cumpleanos=MESSAGE + SIGNATURE)


class Migration(migrations.Migration):
    dependencies = [
        ("configuracion", "0011_cola_mails"),
    ]

    operations = [
        migrations.AlterField(
            model_name="configuraciongeneral",
            name="mensaje_cumpleanos",
            field=models.TextField(blank=True, default=MESSAGE, max_length=1500),
        ),
        migrations.RunPython(drop_signature, restore_signature),
    ]
