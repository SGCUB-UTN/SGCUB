from django.db import migrations
from django.utils import timezone

SCHEDULE_NAME = "Comunicaciones - Despacho de mails"
DISPATCH_TASK = "comunicaciones.tasks.dispatch_mail_queue"


def create_schedule(apps, schema_editor):
    Schedule = apps.get_model("django_q", "Schedule")
    Schedule.objects.update_or_create(
        name=SCHEDULE_NAME,
        defaults={
            "func": DISPATCH_TASK,
            "schedule_type": "I",
            "minutes": 5,
            "repeats": -1,
            "kwargs": "{'q_options': {'save': False}}",
            "next_run": timezone.now(),
        },
    )


def delete_schedule(apps, schema_editor):
    Schedule = apps.get_model("django_q", "Schedule")
    Schedule.objects.filter(name=SCHEDULE_NAME).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("comunicaciones", "0009_cola_mails"),
        ("django_q", "0019_alter_task_options_alter_ormq_key_alter_ormq_lock_and_more"),
    ]

    operations = [
        migrations.RunPython(create_schedule, delete_schedule),
    ]
