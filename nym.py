"""NymVPN's local SOCKS5 interface. Never handles account phrases or payments.

Official CLI setup: https://nym.com/blog/nym-private-agent-access
"""
import shutil
import socket
import subprocess
from urllib.parse import urlsplit

DEFAULT_PROXY = "socks5://127.0.0.1:1080"


class NetworkError(RuntimeError):
    pass


def config(value=None):
    value = {"mode": "direct"} if value is None else value
    if not isinstance(value, dict) or value.get("mode") not in ("direct", "nym"):
        raise ValueError("network mode must be direct or nym")
    if value["mode"] == "direct":
        return {"mode": "direct"}
    url = value.get("proxy", DEFAULT_PROXY)
    try:
        parsed = urlsplit(url)
        port = parsed.port
        if (parsed.scheme != "socks5" or parsed.hostname not in ("127.0.0.1", "localhost", "::1")
                or not port or parsed.username is not None or parsed.password is not None
                or parsed.path or parsed.query or parsed.fragment):
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError("use a local SOCKS5 URL, e.g. socks5://127.0.0.1:1080") from None
    host = "127.0.0.1" if parsed.hostname == "localhost" else parsed.hostname
    return {"mode": "nym", "proxy": f"socks5://{'[' + host + ']' if ':' in host else host}:{port}"}


def check(value, timeout=3):
    """Check SOCKS5 negotiation, not the provider's identity or public exit IP."""
    value = config(value)
    if value["mode"] == "direct":
        return "Direct connection selected"
    parsed = urlsplit(value["proxy"])
    try:
        with socket.create_connection((parsed.hostname, parsed.port), timeout=timeout) as sock:
            sock.sendall(b"\x05\x01\x00")
            reply = b""
            while len(reply) < 2:
                part = sock.recv(2 - len(reply))
                if not part:
                    break
                reply += part
            if reply != b"\x05\x00":
                raise NetworkError("local proxy did not accept unauthenticated SOCKS5")
    except OSError as e:
        raise NetworkError(f"Nym proxy unavailable at {value['proxy']}: {e}. Start NymVPN and enable its SOCKS5 proxy.") from e
    return f"SOCKS5 responds at {value['proxy']}; verify the exit connection in NymVPN"


def enable(value):
    value = config(value)
    if value["mode"] != "nym":
        raise ValueError("select Nym mode first")
    cli = shutil.which("nym-vpnc")
    if not cli:
        raise NetworkError("nym-vpnc is missing. Install the NymVPN CLI, or enable its SOCKS5 proxy manually.")
    parsed = urlsplit(value["proxy"])
    host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
    try:
        result = subprocess.run([cli, "socks5", "enable", "--socks5-address", f"{host}:{parsed.port}", "--exit-random"],
                                capture_output=True, text=True, timeout=45)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise NetworkError(f"Could not enable Nym SOCKS5: {e}") from e
    if result.returncode:
        raise NetworkError("NymVPN could not enable SOCKS5. Check the daemon and account in NymVPN.")
    return check(value)


def browser_options(value):
    value = config(value)
    if value["mode"] == "direct":
        return {}
    # Chromium applies resolver mappings even to the proxy's numeric address.
    # Exempt only this local proxy, so the resolver block cannot disable it.
    proxy_host = urlsplit(value["proxy"]).hostname
    return {"proxy": {"server": value["proxy"], "bypass": "<-loopback>"},
            "args": ["--disable-quic", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                     f"--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE {proxy_host}"]}
