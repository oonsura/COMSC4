"""Take the client address from the APISIX gateway.

In production the container is reachable only through APISIX, so every
request's REMOTE_ADDR is the gateway. APISIX puts the address it received the
request from in X-Real-IP and appends it to X-Forwarded-For. This middleware
copies that address into REMOTE_ADDR and X-Forwarded-For, so the app's own IP
logic (attendance IP check, session device info) sees the real client and a
client cannot claim another address by sending its own X-Forwarded-For.

Requests without these headers (the container healthcheck, local runs) are
left as they are.
"""
import ipaddress


def _valid_ip(value):
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


class ProxyClientIPMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        meta = request.META
        client_ip = meta.get('HTTP_X_REAL_IP', '').strip()
        if not client_ip:
            # Fall back to the hop the gateway appended (the rightmost one).
            forwarded = [p.strip() for p in meta.get('HTTP_X_FORWARDED_FOR', '').split(',') if p.strip()]
            client_ip = forwarded[-1] if forwarded else ''
        if client_ip and _valid_ip(client_ip):
            meta['REMOTE_ADDR'] = client_ip
            meta['HTTP_X_FORWARDED_FOR'] = client_ip
        return self.get_response(request)
