from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from auditoria.services import audit_context, preserve_audit_context
from padron.models import Socio
from .services import create_first_cuota, sync_cuotas_with_member_state
from .models import CuentaCorriente, EstadoCuentaCorrienteChoices


def account_state_for(socio):
    if socio.is_inactive:
        return EstadoCuentaCorrienteChoices.INACTIVO
    return EstadoCuentaCorrienteChoices.ACTIVO


def create_first_cuota_after_account_creation(socio):
    with audit_context(cause=socio.status_event):
        create_first_cuota(Socio.objects.get(pk=socio.pk))


@receiver(post_save, sender=Socio)
def sync_current_account(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    state = account_state_for(instance)
    if created:
        _, account_created = CuentaCorriente.objects.get_or_create(
            socio=instance,
            defaults={"estado_cuenta_corriente": state},
        )
        if account_created:
            transaction.on_commit(preserve_audit_context(
                lambda socio=instance: create_first_cuota_after_account_creation(socio)
            ))
        return
    changed = CuentaCorriente.objects.filter(socio=instance).exclude(estado_cuenta_corriente=state).update(
        estado_cuenta_corriente=state,
    )
    if changed:
        transaction.on_commit(preserve_audit_context(
            lambda socio_id=instance.pk: sync_cuotas_with_member_state(socio_id)
        ))
