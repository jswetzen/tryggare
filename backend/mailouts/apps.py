import logging

from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)


class MailoutsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "mailouts"
    verbose_name = _("Mailouts")

    def ready(self):
        from families.apps import should_start_scheduler

        if not should_start_scheduler():
            return

        from apscheduler.schedulers.background import BackgroundScheduler

        from .tasks import run

        scheduler = BackgroundScheduler()
        # Staff press send and wait to see it leave, so minutes would feel broken.
        scheduler.add_job(run, "interval", seconds=20, id="mailouts")
        scheduler.start()
        logger.info("Mailout scheduler started (every 20 seconds)")
