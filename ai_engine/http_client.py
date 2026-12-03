"""Public HTTPS inference endpoints, pinned to a validated IP per connection.

Rejects redirects, proxy environment variables and private/metadata endpoints.
Local inference uses its separate literal-loopback-only client.
"""
import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urlsplit
import urllib.request


def validate_base_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.port not in (None, 443)):
        raise ValueError('External LLM URL must use HTTPS port 443 without credentials, query or fragment')
    if parsed.hostname.lower() == 'localhost':
        raise ValueError('Use the self-hosted profile for local inference')
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        return url.rstrip('/')
    if not address.is_global:
        raise ValueError('External inference requires a public address')
    return url.rstrip('/')


class PublicHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise ValueError('Private inference endpoint refused')
        # Pin the connection to the checked address; TLS still verifies the original hostname.
        original = self._create_connection
        self._create_connection = lambda address, timeout, source_address=None: original(
            (addresses[0][4][0], self.port), timeout, source_address)
        try:
            super().connect()
        finally:
            self._create_connection = original


class PublicHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, request):
        return self.do_open(PublicHTTPSConnection, request, context=ssl.create_default_context())


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Inference redirects are forbidden')


def public_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), PublicHTTPSHandler(), NoRedirect())
