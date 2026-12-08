"""Pinned-IP HTTP client for public OSINT requests and configured provider endpoints.

Public GET/TLS destinations must resolve only to global addresses and use ports 80/443.
Configured GET and POST integrations require exact host allowlists; private-network access
is opt-in for the exact configured host. Requests pin DNS results, cap response sizes, and
never follow redirects. POST additionally caps the request body and validates successful
response content types.
"""
import http.client
import ipaddress
import json
import socket
import ssl
from urllib.parse import urlencode, urlsplit, urljoin
from app.core.config import settings
from app.core.logging import get_logger

_log = get_logger("safe_http")


class SafeFetchError(Exception):
    pass


def resolve_public(hostname: str, *, allow_private: bool = False) -> list[str]:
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
    if allow_private:
        if any(not (address.is_private or address.is_loopback) or address.is_link_local or address.is_multicast or address.is_reserved for address in parsed):
            raise SafeFetchError("Explicit private-provider host resolved outside permitted private address space")
    elif any(not address.is_global for address in parsed):
        raise SafeFetchError("Refusing a host that resolves to a non-public IP address")
    return addresses


def _safe_http_request_once(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
    max_bytes: int | None = None,
    allowed_hosts: tuple[str, ...] | list[str] | None = None,
    allow_private_hosts: tuple[str, ...] | list[str] = (),
    allowed_ports: tuple[int, ...] = (80, 443),
    timeout_seconds: int | float | None = None,
) -> tuple[int, dict[str, str], bytes]:
    method = method.upper()
    if method not in {"GET", "POST"}:
        raise SafeFetchError("Only GET and POST are supported")
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise SafeFetchError("Only absolute HTTP(S) URLs are allowed")
    if parts.username or parts.password:
        raise SafeFetchError("Credentials in URLs are not permitted")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
    except (UnicodeError, ValueError) as exc:
        raise SafeFetchError("Invalid destination hostname or port") from exc
    normalized_allowlist = {item.encode("idna").decode("ascii").lower().rstrip(".") for item in (allowed_hosts or ())}
    private_allowlist = {item.encode("idna").decode("ascii").lower().rstrip(".") for item in allow_private_hosts}
    if method == "POST" and (not normalized_allowlist or host not in normalized_allowlist):
        raise SafeFetchError("POST host is not present in the explicit provider allowlist")
    if method == "GET" and normalized_allowlist and host not in normalized_allowlist:
        raise SafeFetchError("GET host is not present in the explicit provider allowlist")
    if port not in allowed_ports:
        raise SafeFetchError("Only standard HTTP and HTTPS ports are permitted by this request")
    addresses = resolve_public(host, allow_private=host in private_allowlist)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    default_port = 443 if parts.scheme == "https" else 80
    authority = f"[{host}]" if ":" in host else host
    host_header = authority if port == default_port else f"{authority}:{port}"
    request_headers = {
        "Host": host_header,
        "User-Agent": "ARGUS-OSINT/0.1 (passive research; contact: local operator)",
        "Accept": "text/html,application/json,text/plain,*/*;q=0.5",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    if headers:
        request_headers.update(headers)
    if method == "POST":
        request_headers["Content-Length"] = str(len(body))
    timeout = min(120.0, max(1.0, float(timeout_seconds if timeout_seconds is not None else settings.request_timeout_seconds)))
    last_error = None
    for address in addresses:
        sock = None
        try:
            sock = socket.create_connection((address, port), timeout=timeout)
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
            if method == "POST":
                limit = max(1, min(limit, settings.max_http_response_bytes, 10_000_000))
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
    _log.warning("egress request failed", extra={"structured": {"method": method, "host": host, "port": port, "error": type(exc).__name__ if (exc := last_error) else "unknown"}})
    raise SafeFetchError(f"Could not fetch public host: {last_error}")


def _safe_http_get_once(url: str, headers: dict[str, str] | None = None, max_bytes: int | None = None) -> tuple[int, dict[str, str], bytes]:
    return _safe_http_request_once("GET", url, headers=headers, max_bytes=max_bytes)


def _safe_post(
    url: str,
    body: bytes,
    *,
    allowed_hosts: tuple[str, ...] | list[str],
    content_type: str,
    headers: dict[str, str] | None = None,
    max_bytes: int | None = None,
    max_request_bytes: int = 1_000_000,
    allow_private_hosts: tuple[str, ...] | list[str] = (),
    allowed_ports: tuple[int, ...] = (443,),
    expected_response_type: str = "application/json",
    timeout_seconds: int | float | None = None,
) -> tuple[int, dict[str, str], bytes]:
    if not allowed_hosts:
        raise SafeFetchError("An explicit provider host allowlist is required for POST")
    parts = urlsplit(url)
    if parts.scheme != "https" and not allow_private_hosts:
        raise SafeFetchError("Provider POST requires HTTPS")
    if parts.scheme != "https" and not (parts.hostname and parts.hostname.lower() in {host.lower() for host in allow_private_hosts}):
        raise SafeFetchError("Non-HTTPS POST is restricted to an explicitly allowlisted private provider")
    if len(body) > min(max_request_bytes, 1_000_000):
        raise SafeFetchError("request body exceeded configured size limit")
    request_headers = {"Content-Type": content_type, "Accept": expected_response_type or "*/*"}
    if headers:
        forbidden = {"host", "content-length", "transfer-encoding", "connection"}
        for key, value in headers.items():
            if key.lower() in forbidden or "\r" in key or "\n" in key or "\r" in value or "\n" in value:
                raise SafeFetchError("Unsafe or reserved request header supplied")
        request_headers.update(headers)
    status, response_headers, response_body = _safe_http_request_once(
        "POST", url, headers=request_headers, body=body, max_bytes=max_bytes,
        allowed_hosts=allowed_hosts, allow_private_hosts=allow_private_hosts, allowed_ports=allowed_ports,
        timeout_seconds=timeout_seconds,
    )
    response_type = response_headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if 200 <= status < 300 and expected_response_type and (not response_type or expected_response_type not in response_type):
        raise SafeFetchError("Provider returned an unexpected content type")
    return status, response_headers, response_body


def safe_http_post_form(
    url: str,
    form: dict[str, str],
    headers: dict[str, str] | None = None,
    max_bytes: int | None = None,
    *,
    allowed_hosts: tuple[str, ...] | list[str] = (),
    max_request_bytes: int = 1_000_000,
    expected_response_type: str = "application/json",
) -> tuple[int, dict[str, str], bytes]:
    """POST bounded URL-encoded data to an exact allowlisted HTTPS provider host."""
    body = urlencode(form).encode("utf-8")
    return _safe_post(url, body, allowed_hosts=allowed_hosts, content_type="application/x-www-form-urlencoded", headers=headers, max_bytes=max_bytes, max_request_bytes=max_request_bytes, expected_response_type=expected_response_type)


def safe_http_post_json(
    url: str,
    payload: dict,
    headers: dict[str, str] | None = None,
    max_bytes: int | None = None,
    *,
    allowed_hosts: tuple[str, ...] | list[str],
    max_request_bytes: int = 1_000_000,
    allow_private_hosts: tuple[str, ...] | list[str] = (),
    allowed_ports: tuple[int, ...] = (443,),
    expected_response_type: str = "application/json",
    timeout_seconds: int | float | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """POST bounded JSON to an exact allowlisted provider, pinning resolved addresses.

    Private destinations are limited to exact caller-supplied allowlist entries and ports.
    Redirects are never followed; GET retains its separate explicit redirect policy.
    """
    try:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise SafeFetchError("JSON request body is not serializable") from exc
    return _safe_post(
        url, body, allowed_hosts=allowed_hosts, content_type="application/json", headers=headers,
        max_bytes=max_bytes, max_request_bytes=max_request_bytes, allow_private_hosts=allow_private_hosts,
        allowed_ports=allowed_ports, expected_response_type=expected_response_type,
        timeout_seconds=timeout_seconds,
    )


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

def safe_http_get_configured(
    url: str,
    *,
    allowed_hosts: tuple[str, ...] | list[str],
    allow_private_hosts: tuple[str, ...] | list[str] = (),
    allowed_ports: tuple[int, ...] = (80, 443),
    headers: dict[str, str] | None = None,
    max_bytes: int = 1_500_000,
    timeout_seconds: int | float | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """GET an exact operator-configured provider endpoint without following redirects.

    Private/loopback destinations are possible only when the operator explicitly names
    that hostname in ``allow_private_hosts``. DNS answers are still pinned and must all
    remain in private address space. This is intended for configured local SearXNG, not
    for caller-supplied URLs.
    """
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise SafeFetchError("Configured provider URL must be an absolute HTTP(S) URL without credentials")
    try:
        host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        allowed = {item.encode("idna").decode("ascii").lower().rstrip(".") for item in allowed_hosts}
        private = {item.encode("idna").decode("ascii").lower().rstrip(".") for item in allow_private_hosts}
    except (UnicodeError, ValueError) as exc:
        raise SafeFetchError("Invalid configured provider hostname or port") from exc
    if host not in allowed:
        raise SafeFetchError("Configured provider hostname is not allowlisted")
    if port not in allowed_ports:
        raise SafeFetchError("Configured provider port is not allowlisted")
    return _safe_http_request_once(
        "GET", url, headers=headers, max_bytes=max_bytes, allowed_hosts=allowed,
        allow_private_hosts=private, allowed_ports=allowed_ports, timeout_seconds=timeout_seconds,
    )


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
