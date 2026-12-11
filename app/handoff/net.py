"""Outgoing requests. Two rules: public services are reached only at their fixed host names, over https;
our own model servers are reached only at private network addresses. Redirects are refused, so neither rule can be sidestepped."""
import ipaddress, json, re, socket, urllib.error, urllib.request
from urllib.parse import urlencode, urlparse


class NetError(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_open = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect).open      # tests replace this with a fake


def is_private(url: str) -> bool:
    """True for http(s) addresses that only exist on this machine, our network or Tailscale."""
    u = urlparse(url or "")
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    try:
        found = {i[4][0] for i in socket.getaddrinfo(u.hostname, u.port or 80, proto=socket.IPPROTO_TCP)}
    except (OSError, UnicodeError):
        return False
    ips = [ipaddress.ip_address(x.split("%")[0]) for x in found]
    return bool(ips) and all(not i.is_global and not i.is_link_local and not i.is_unspecified and not i.is_multicast for i in ips)


def request(url, data=None, headers=None, form=False, timeout=20, hosts=None, raw=False, limit=20_000_000):
    """hosts: the public host names allowed for this call. Without hosts, the address must be private."""
    u = urlparse(url)
    if hosts is not None:
        if u.scheme != "https" or u.hostname not in hosts:
            raise NetError(f"blocked: {u.hostname} is not an allowed address")
    elif not is_private(url):
        raise NetError("blocked: that address is not on our own network")
    h, body = dict(headers or {}), None
    if data is not None:
        body = urlencode(data).encode() if form else json.dumps(data).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    try:
        with _open(urllib.request.Request(url, data=body, headers=h), timeout=timeout) as r:
            out = r.read(limit)
    except urllib.error.HTTPError as e:
        text = e.read(3000).decode("utf-8", "replace")
        try:
            err = json.loads(text).get("error")
            text = err.get("message") if isinstance(err, dict) else str(err or text)
        except (ValueError, AttributeError):
            pass
        raise NetError(f"HTTP {e.code}: {str(text)[:250]}")
    except (urllib.error.URLError, OSError) as e:
        why = str(getattr(e, "reason", e))
        raise NetError("no answer (timed out)" if "timed out" in why else "could not connect: " + why[:150])
    if raw:
        return out
    try:
        return json.loads(out)
    except ValueError:
        raise NetError("unexpected reply")


def redact(text, secrets):
    for v in secrets.values():
        if isinstance(v, str) and len(v) >= 6:
            text = text.replace(v, "***")
    return re.sub(r"bot\d+:[A-Za-z0-9_-]{20,}", "bot***", text)
