"""Small pinned-IP HTTP client for public OSINT endpoints and user-authorized websites.

It refuses private, loopback, link-local, multicast, reserved and non-global destinations,
only permits ports 80/443, caps response size, and follows redirects only when explicitly
enabled by a collector; every redirect destination is independently revalidated.
"""
import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urlencode, urlsplit, urljoin
from app.core.config import settings


class SafeFetchError(Exception):
    pass


def resolve_public(hostname: str) -> list[str]:
    try:
        literal = ipaddress.ip_address(hostname)
        addresses = [str(literal)]
    except ValueError:
        try:
            records = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
            addresses = list(dict.fromkeys(item[4][0] for item in records))
        except socket.gaierror as exc:
            raise SafeFetchError(f"DNS lookup failed: {exc}") from exc
    if not addresses:
        raise SafeFetchError("Host did not resolve")
    parsed = [ipaddress.ip_address(address) for address in addresses]
    if any(not address.is_global for address in parsed):
        raise SafeFetchError("Refusing a host that resolves to a non-public IP address")
    return addresses


def _safe_http_request_once(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
    max_bytes: int | None = None,
) -> tuple[int, dict[str, str], bytes]:
    method = method.upper()
    if method not in {"GET", "POST"}:
        raise SafeFetchError("Only GET and POST are supported")
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise SafeFetchError("Only absolute HTTP(S) URLs are allowed")
    if parts.username or parts.password:
        raise SafeFetchError("Credentials in URLs are not permitted")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if port not in {80, 443}:
        raise SafeFetchError("Only standard HTTP and HTTPS ports are permitted")
    host = parts.hostname.encode("idna").decode("ascii")
    addresses = resolve_public(host)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    request_headers = {
        "Host": host,
        "User-Agent": "ARGUS-OSINT/0.1 (passive research; contact: local operator)",
        "Accept": "text/html,application/json,text/plain,*/*;q=0.5",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    if headers:
        request_headers.update(headers)
    if method == "POST":
        request_headers["Content-Length"] = str(len(body))
    last_error = None
    for address in addresses:
        sock = None
        try:
            sock = socket.create_connection((address, port), timeout=settings.request_timeout_seconds)
            if parts.scheme == "https":
                context = ssl.create_default_context()
                sock = context.wrap_socket(sock, server_hostname=host)
            header_text = f"{method} " + path.replace("\r", "").replace("\n", "") + " HTTP/1.1\r\n"
            for key, value in request_headers.items():
                if "\r" in key or "\n" in key or "\r" in value or "\n" in value:
                    continue
                header_text += f"{key}: {value}\r\n"
            sock.sendall((header_text + "\r\n").encode("iso-8859-1") + body)
            response = http.client.HTTPResponse(sock)
            response.begin()
            limit = max_bytes if max_bytes is not None else settings.max_http_response_bytes
            response_body = response.read(limit + 1)
            if len(response_body) > limit:
                raise SafeFetchError("Response exceeded configured size limit")
            return response.status, {key.lower(): value for key, value in response.getheaders()}, response_body
        except SafeFetchError:
            raise
        except Exception as exc:
            last_error = exc
        finally:
            if sock:
                try:
                    sock.close()
                except OSError:
                    pass
    raise SafeFetchError(f"Could not fetch public host: {last_error}")


def _safe_http_get_once(url: str, headers: dict[str, str] | None = None, max_bytes: int | None = None) -> tuple[int, dict[str, str], bytes]:
    return _safe_http_request_once("GET", url, headers=headers, max_bytes=max_bytes)


def safe_http_post_form(
    url: str,
    form: dict[str, str],
    headers: dict[str, str] | None = None,
    max_bytes: int | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """POST URL-encoded data to a validated public HTTPS endpoint; redirects are never followed."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise SafeFetchError("Form POST requires HTTPS")
    body = urlencode(form).encode("utf-8")
    limit = settings.max_http_response_bytes if max_bytes is None else max_bytes
    if len(body) > min(limit, 1_000_000):
        raise SafeFetchError("Request body exceeded configured size limit")
    request_headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    return _safe_http_request_once("POST", url, headers=request_headers, body=body, max_bytes=max_bytes)


def safe_http_get(url: str, headers: dict[str, str] | None = None, max_redirects: int = 0, max_bytes: int | None = None) -> tuple[int, dict[str, str], bytes]:
    """Fetch with optional, per-hop validated redirects (disabled by default)."""
    current = url
    visited: set[str] = set()
    redirect_statuses = {301, 302, 303, 307, 308}
    for hop in range(max_redirects + 1):
        if current in visited:
            raise SafeFetchError("Redirect loop detected")
        visited.add(current)
        if max_bytes is None:
            status, response_headers, body = _safe_http_get_once(current, headers)
        else:
            status, response_headers, body = _safe_http_get_once(current, headers, max_bytes=max_bytes)
        if status not in redirect_statuses or not response_headers.get("location"):
            response_headers["x-argus-final-url"] = current
            return status, response_headers, body
        if hop >= max_redirects:
            response_headers["x-argus-final-url"] = current
            return status, response_headers, body
        next_url = urljoin(current, response_headers["location"])
        current_parts = urlsplit(current)
        next_parts = urlsplit(next_url)
        if current_parts.scheme == "https" and next_parts.scheme != "https":
            raise SafeFetchError("HTTPS redirect downgrade refused")
        # The next hop is resolved and checked for public IPs before connecting.
        current = next_url
    raise SafeFetchError("Too many redirects")

def safe_tls_inspect(hostname: str) -> dict:
    """TLS handshake pinned to a resolved public IP; returns certificate metadata."""
    host = hostname.encode("idna").decode("ascii")
    addresses = resolve_public(host)
    last_error = None
    for address in addresses:
        raw = None
        wrapped = None
        try:
            raw = socket.create_connection((address, 443), timeout=settings.request_timeout_seconds)
            context = ssl.create_default_context()
            wrapped = context.wrap_socket(raw, server_hostname=host)
            return {"certificate": wrapped.getpeercert(), "cipher": wrapped.cipher(), "tls_version": wrapped.version()}
        except Exception as exc:
            last_error = exc
        finally:
            if wrapped:
                wrapped.close()
            elif raw:
                raw.close()
    raise SafeFetchError(f"TLS inspection failed: {last_error}")
