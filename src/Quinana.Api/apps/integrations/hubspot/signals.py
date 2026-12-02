from django.db.models.signals import post_save
from django.dispatch import receiver

from tours.models import LeadCotizacion, SincronizacionContacto

from . import inmediato

Sync = LeadCotizacion.EstadoSincronizacion


@receiver(post_save, sender=LeadCotizacion, dispatch_uid="hubspot_lead_nuevo")
def lead_nuevo(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        inmediato.enviar_lead(instance)


@receiver(post_save, sender=SincronizacionContacto, dispatch_uid="hubspot_contacto_pendiente")
def contacto_pendiente(sender, instance, raw=False, **kwargs):
    if not raw and instance.estado_sincronizacion == Sync.PENDIENTE:
        inmediato.enviar_contacto(instance)
