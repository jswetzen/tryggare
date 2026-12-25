"""
Unit tests for notifications: provider selection and the SMTP/Null providers.
"""

import pytest
from django.core import mail
from django.test import override_settings

from notifications.models import EmailSendLog
from notifications.providers import (
    DisabledProvider,
    NullProvider,
    SmtpProvider,
    get_provider,
)
from notifications.testing import mail_provider


@pytest.mark.django_db
class TestGetProvider:
    @override_settings(DEMO_MODE=False)
    def test_returns_smtp_provider_when_configured(self):
        mail_provider()
        assert isinstance(get_provider(), SmtpProvider)

    @override_settings(DEMO_MODE=False)
    def test_returns_disabled_provider_when_none_carries_registration_mail(self):
        mail_provider(for_registrations=False)
        assert isinstance(get_provider(), DisabledProvider)

    @override_settings(DEMO_MODE=True)
    def test_returns_null_provider_in_demo_mode_even_if_configured(self):
        mail_provider()
        assert isinstance(get_provider(), NullProvider)


class TestSmtpProvider:
    @pytest.mark.django_db
    def test_send_lands_in_outbox(self, settings):
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
        assert (
            SmtpProvider(mail_provider()).send(
                to="guardian@example.com", subject="Subject", body="Body text"
            )
            is True
        )
        assert len(mail.outbox) == 1
        sent = mail.outbox[0]
        assert sent.to == ["guardian@example.com"]
        assert sent.subject == "Subject"
        # The provider's terms ask for the organizer's address in every mail.
        assert sent.body == "Body text\n\n--\nLägret\nVägen 1, 123 45 Orten\n"

    @pytest.mark.django_db
    def test_send_records_a_send_log_entry(self, settings):
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
        SmtpProvider(mail_provider()).send(
            to="guardian@example.com", subject="Subject", body="Body"
        )
        assert EmailSendLog.objects.count() == 1

    @pytest.mark.django_db
    @override_settings(EMAIL_SEND_BUDGET_MAX=3)
    def test_refuses_to_send_past_budget(self, settings):
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
        provider = SmtpProvider(mail_provider())
        for _ in range(3):
            provider.send(to="guardian@example.com", subject="s", body="b")
        assert len(mail.outbox) == 3

        sent = provider.send(to="guardian@example.com", subject="s", body="b")
        assert sent is False

        assert len(mail.outbox) == 3
        assert EmailSendLog.objects.count() == 3

    @pytest.mark.django_db
    @override_settings(EMAIL_SEND_BUDGET_MAX=1, EMAIL_SEND_BUDGET_WINDOW_HOURS=4)
    def test_old_sends_outside_window_do_not_count_against_budget(self, settings):
        from datetime import timedelta

        from django.utils import timezone

        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
        stale = EmailSendLog.objects.create()
        EmailSendLog.objects.filter(pk=stale.pk).update(
            sent_at=timezone.now() - timedelta(hours=5)
        )

        SmtpProvider(mail_provider()).send(
            to="guardian@example.com", subject="s", body="b"
        )

        assert len(mail.outbox) == 1


class TestNullProvider:
    def test_send_is_a_true_no_op(self, caplog):
        sent = NullProvider().send(
            to="guardian@example.com", subject="Subject", body="Body"
        )
        assert sent is True  # simulated delivery, see NullProvider
        assert len(mail.outbox) == 0
        assert "guardian@example.com" in caplog.text

    def test_send_logs_the_body(self, caplog):
        NullProvider().send(
            to="guardian@example.com",
            subject="Verify your registration",
            body="Click https://example.com/verify/abc123 to confirm.",
        )
        assert "https://example.com/verify/abc123" in caplog.text


class TestDisabledProvider:
    def test_send_is_a_true_no_op(self, caplog):
        sent = DisabledProvider().send(
            to="guardian@example.com", subject="Subject", body="Body"
        )
        assert sent is False
        assert len(mail.outbox) == 0

    def test_send_does_not_log_the_body_or_token(self, caplog):
        DisabledProvider().send(
            to="guardian@example.com",
            subject="Verify your registration",
            body="Click https://example.com/verify/abc123 to confirm.",
        )
        assert "https://example.com/verify/abc123" not in caplog.text
        assert "abc123" not in caplog.text

    def test_send_still_names_recipient_and_subject(self, caplog):
        DisabledProvider().send(
            to="guardian@example.com",
            subject="Verify your registration",
            body="Click https://example.com/verify/abc123 to confirm.",
        )
        assert "guardian@example.com" in caplog.text
        assert "Verify your registration" in caplog.text
