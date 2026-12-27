import logging

from django.db import close_old_connections

from .sending import run_mailouts

logger = logging.getLogger(__name__)


def run():
    """Often enough to meet a restarted database, so a dead connection must not
    be kept for the next run."""
    close_old_connections()
    try:
        run_mailouts()
    except Exception:
        logger.exception("Mailout run failed")
    finally:
        close_old_connections()
