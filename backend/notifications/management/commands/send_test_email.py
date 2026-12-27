from django.core.management.base import BaseCommand, CommandError

from notifications import testmode
from notifications.providers import DisabledProvider, get_provider


class Command(BaseCommand):
    help = (
        "Send a one-off test email through the configured notification "
        "provider, to verify SMTP sending actually works end-to-end."
    )

    def add_arguments(self, parser):
        parser.add_argument("to", help="Recipient email address.")

    def handle(self, *args, **options):
        to = options["to"]
        if testmode.captures(to):
            raise CommandError(
                f"Test mode is on and {to} is not on its list: nothing was sent. "
                "See Test mode in Django admin."
            )
        provider = get_provider()

        if isinstance(provider, DisabledProvider):
            self.stdout.write(
                self.style.WARNING(
                    "No mail provider is used for registration mail: nothing was "
                    f"sent to {to}. Add one in Django admin under Mail providers."
                )
            )
            return

        sent = provider.send(
            to=to,
            subject="Tryggare Moln test email",
            body="This is a test email confirming SMTP sending is configured correctly.",
        )
        if not sent:
            raise CommandError(
                f"The email to {to} was not sent: the send budget is used up "
                "(EMAIL_SEND_BUDGET_MAX). Try again later."
            )
        self.stdout.write(self.style.SUCCESS(f"Sent test email to {to}."))
