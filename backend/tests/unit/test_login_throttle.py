import base64

import pytest
from django.core.cache import cache

from accounts.login_throttle import MAX_FAILURES_PER_ACCOUNT, MAX_FAILURES_PER_ADDRESS
from accounts.models import AdminUser

PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def staff(db):
    return AdminUser.objects.create_superuser(username="boss", password=PASSWORD)


def _admin_login(client, username, password, address="203.0.113.5"):
    client.post(
        "/admin/login/",
        {"username": username, "password": password},
        HTTP_X_FORWARDED_FOR=address,
    )
    return "_auth_user_id" in client.session


def test_admin_login_refuses_the_right_password_after_too_many_failures(client, staff):
    for _ in range(MAX_FAILURES_PER_ACCOUNT):
        assert not _admin_login(client, "boss", "wrong")
    assert not _admin_login(client, "boss", PASSWORD)


def test_a_colleague_on_the_same_address_can_still_log_in(client, staff):
    for _ in range(MAX_FAILURES_PER_ACCOUNT):
        _admin_login(client, "someone-else", "wrong")
    assert _admin_login(client, "boss", PASSWORD)


def test_the_account_is_not_locked_from_another_address(client, staff):
    for _ in range(MAX_FAILURES_PER_ACCOUNT):
        _admin_login(client, "boss", "wrong")
    assert _admin_login(client, "boss", PASSWORD, address="198.51.100.9")


def test_a_client_supplied_forwarded_entry_does_not_reset_the_count(client, staff):
    for n in range(MAX_FAILURES_PER_ACCOUNT):
        _admin_login(client, "boss", "wrong", address=f"10.0.0.{n}, 203.0.113.5")
    assert not _admin_login(client, "boss", PASSWORD)


def test_many_names_from_one_address_are_limited_too(client, staff):
    for n in range(MAX_FAILURES_PER_ADDRESS):
        _admin_login(client, f"guess-{n}", "wrong")
    assert not _admin_login(client, "boss", PASSWORD)


def test_the_api_does_not_take_a_password_in_the_authorization_header(client, staff):
    credentials = base64.b64encode(f"boss:{PASSWORD}".encode()).decode()
    response = client.get("/api/families/", HTTP_AUTHORIZATION=f"Basic {credentials}")
    assert response.status_code == 403
