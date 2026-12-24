import uuid

from django.db import models


class EmailSendLog(models.Model):
    """One row per mail handed to a mail server.

    Exists solely to let the send limits count sends in a trailing window:
    providers.py for registration mail, bulk.py for mailouts, each its own.
    """

    class Channel(models.TextChoices):
        REGISTRATION = "registration"
        MAILOUT = "mailout"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sent_at = models.DateTimeField(auto_now_add=True)
    channel = models.CharField(
        max_length=20, choices=Channel.choices, default=Channel.REGISTRATION
    )

    class Meta:
        indexes = [models.Index(fields=["channel", "sent_at"])]
