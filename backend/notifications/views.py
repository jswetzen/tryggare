from django.http import JsonResponse
from django.views.decorators.http import require_GET

from . import testmode


@require_GET
def mail_test_mode(request):
    """For the notice on every page that promises a mail, also the public ones.
    No throttle and no addresses: only how many there are."""
    on = testmode.is_on()
    return JsonResponse({"on": on, "addresses": len(testmode.addresses()) if on else 0})
