"""
On user creation:
  - Ensure role-specific profile exists (FarmerProfile / WorkerProfile / OrganizationProfile)
  - Send welcome notification
Failures are swallowed so signup never breaks.
"""
import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import User, Role

logger = logging.getLogger(__name__)


@receiver(post_save, sender=User)
def _on_user_created(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return

    try:
        if instance.role == Role.FARMER:
            from apps.farmers.models import FarmerProfile
            FarmerProfile.objects.get_or_create(user=instance)
        elif instance.role == Role.WORKER:
            from apps.workers.models import WorkerProfile
            WorkerProfile.objects.get_or_create(user=instance)
        elif instance.role == Role.ORGANIZATION:
            from .models import OrganizationProfile
            OrganizationProfile.objects.get_or_create(
                user=instance,
                defaults={'legal_name': instance.full_name or instance.phone},
            )
    except Exception:
        logger.exception('profile creation failed for user %s', instance.id)

    try:
        from apps.notifications import services as notif
        notif.notify_welcome(instance)
    except Exception:
        logger.exception('welcome notification failed for user %s', instance.id)