import hashlib
from unittest.mock import patch

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _small_puzzle(settings):
    cache.clear()
    settings.PROOF_OF_WORK_MAX = 50


def solve():
    challenge = APIClient().get("/api/proof-of-work/").data
    for number in range(challenge["max"] + 1):
        attempt = f"{challenge['prefix']}{number}".encode()
        if hashlib.sha256(attempt).hexdigest() == challenge["digest"]:
            return challenge["token"], number
    raise AssertionError("no solution")


def submit(answer=None):
    headers = {} if answer is None else {"X-Proof-Of-Work": answer}
    return APIClient().post("/api/registrations/", {}, format="json", headers=headers)


def was_let_through(response):
    """An empty registration that passes the check fails on its missing fields."""
    assert response.status_code == 400
    return "contact_email" in response.data


def test_a_solved_challenge_works_once():
    token, number = solve()
    assert was_let_through(submit(f"{token}:{number}"))
    assert not was_let_through(submit(f"{token}:{number}"))


def test_anything_else_is_refused():
    token, number = solve()
    for answer in (None, "", ":", "x:1", f"{token}:{number + 1}", f"{token}x:{number}"):
        response = submit(answer)
        assert not was_let_through(response), answer
        assert "try again" in response.data["detail"]


def test_an_old_challenge_is_refused():
    token, number = solve()
    with patch("accounts.proof_of_work.MAX_AGE_SECONDS", -1):
        assert not was_let_through(submit(f"{token}:{number}"))
    assert was_let_through(submit(f"{token}:{number}"))


def test_the_invitations_page_is_protected_too():
    with patch("mailouts.public_views.invitations.offered", return_value=True):
        refused = APIClient().post("/api/invitations/", {}, format="json")
        token, number = solve()
        let_through = APIClient().post(
            "/api/invitations/",
            {},
            format="json",
            headers={"X-Proof-Of-Work": f"{token}:{number}"},
        )
    assert "try again" in refused.data["detail"]
    assert "email" in let_through.data


def test_zero_turns_it_off(settings):
    settings.PROOF_OF_WORK_MAX = 0
    assert was_let_through(submit())
    # The browser asks regardless, so there must be an answer to find.
    assert solve()[1] == 0
