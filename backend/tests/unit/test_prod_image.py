from pathlib import Path

from django.conf import settings

BACKEND = Path(settings.BASE_DIR)


def test_the_production_image_contains_every_installed_app():
    """Dockerfile.prod copies the apps one by one; a missing one stops the app
    from starting, and only in production."""
    dockerfile = (BACKEND / "Dockerfile.prod").read_text()
    ours = [
        app.split(".")[0]
        for app in settings.INSTALLED_APPS
        if (BACKEND / app.split(".")[0]).is_dir()
    ]
    assert "mailouts" in ours
    missing = [app for app in ours if f"backend/{app} ./{app}\n" not in dockerfile]
    assert missing == []
