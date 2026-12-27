"""Give existing Koordinator and Administratör groups the mailout permissions.

``roles.py`` lists them for Koordinator (Administratör is a superset). 0003 is
create-if-absent and never syncs, so groups that already exist need this. Same
reasoning and shape as 0006. Reversible.
"""

from django.db import migrations

GROUP_NAMES = ("Koordinator", "Administratör")

MAILOUT_PERMISSIONS = tuple(
    ("mailouts", f"{verb}_{model}")
    for model in ("mailout", "savedfilter")
    for verb in ("view", "add", "change", "delete")
)


def _ensure_permission_rows(schema_editor):
    from django.apps import apps as global_apps
    from django.contrib.auth.management import create_permissions

    create_permissions(
        global_apps.get_app_config("mailouts"),
        verbosity=0,
        using=schema_editor.connection.alias,
    )


def _permissions(apps, db):
    Permission = apps.get_model("auth", "Permission")
    found = []
    for app_label, codename in MAILOUT_PERMISSIONS:
        permission = (
            Permission.objects.using(db)
            .filter(content_type__app_label=app_label, codename=codename)
            .first()
        )
        if permission is not None:
            found.append(permission)
    return found


def forwards(apps, schema_editor):
    _ensure_permission_rows(schema_editor)
    db = schema_editor.connection.alias
    Group = apps.get_model("auth", "Group")
    permissions = _permissions(apps, db)
    for group in Group.objects.using(db).filter(name__in=GROUP_NAMES):
        group.permissions.add(*permissions)


def backwards(apps, schema_editor):
    db = schema_editor.connection.alias
    Group = apps.get_model("auth", "Group")
    permissions = _permissions(apps, db)
    for group in Group.objects.using(db).filter(name__in=GROUP_NAMES):
        group.permissions.remove(*permissions)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0006_grant_feature_request_triage"),
        ("mailouts", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
