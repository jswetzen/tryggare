from django.db import migrations, models


def from_use_tls(apps, schema_editor):
    MailProvider = apps.get_model("notifications", "MailProvider")
    MailProvider.objects.using(schema_editor.connection.alias).filter(
        use_tls=False
    ).update(encryption="none")


def to_use_tls(apps, schema_editor):
    MailProvider = apps.get_model("notifications", "MailProvider")
    MailProvider.objects.using(schema_editor.connection.alias).filter(
        encryption="none"
    ).update(use_tls=False)


class Migration(migrations.Migration):
    dependencies = [("notifications", "0003_mail_provider")]

    operations = [
        migrations.AddField(
            model_name="mailprovider",
            name="encryption",
            field=models.CharField(
                choices=[
                    ("starttls", "STARTTLS (usually port 587)"),
                    ("tls", "TLS from the start (usually port 465)"),
                    ("none", "None (usually port 25)"),
                ],
                default="starttls",
                help_text="Choose none only for a server on your own network.",
                max_length=10,
                verbose_name="Encryption",
            ),
        ),
        migrations.RunPython(from_use_tls, to_use_tls),
        migrations.RemoveField(model_name="mailprovider", name="use_tls"),
        migrations.AddField(
            model_name="mailprovider",
            name="verify_certificate",
            field=models.BooleanField(
                default=True,
                help_text="Turn off only for a server on your own network with a certificate you made yourself.",
                verbose_name="Check the server's certificate",
            ),
        ),
        migrations.AlterField(
            model_name="mailprovider",
            name="username",
            field=models.CharField(
                blank=True,
                help_text="Leave empty if the server needs no login.",
                max_length=255,
                verbose_name="Username",
            ),
        ),
    ]
