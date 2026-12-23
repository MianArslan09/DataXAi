"""Middleware used by the development settings only."""

import ipaddress

from django.http import HttpResponseForbidden


def _is_loopback(address: str) -> bool:
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    mapped = getattr(parsed, "ipv4_mapped", None)
    return (mapped or parsed).is_loopback


class LocalOnlyMiddleware:
    """Refuse requests from other computers.

    Debug mode shows internal details on error pages. This keeps them on this computer
    even if the development server is started on a network address.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not _is_loopback(request.META.get("REMOTE_ADDR", "")):
            return HttpResponseForbidden("The development server accepts local requests only.")
        return self.get_response(request)
