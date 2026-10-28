"""
How phones on the shop Wi-Fi reach this PC (D18): its name address
(http://<computer name>.local, answered by Windows or macOS itself, never changes) and its
number address (http://192.168.x.x, works on every phone, may change).
"""

import ipaddress
import re
import socket


def _is_lan(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return ip.version == 4 and ip.is_private and not ip.is_loopback and not ip.is_link_local


def lan_addresses() -> list[str]:
    """
    Private IPv4 addresses of this PC, the one it uses to reach the router
    first. Docker / VirtualBox / WSL adapters also have private addresses; they
    come after it.
    """
    found = []
    try:
        # Connecting a UDP socket sends nothing; it only asks the system which
        # address it would use for the default route (the router).
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    return [a for a in dict.fromkeys(found) if _is_lan(a)]


def local_name() -> str | None:
    """'protocool.local': this PC's name on the Wi-Fi, if it is a valid one."""
    name = socket.gethostname().lower().removesuffix(".local")  # a Mac's name already ends in .local
    return f"{name}.local" if re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", name) else None


def site_url(host: str, port, scheme: str = "http") -> str:
    """http://host/ — the port only when it is not the standard one (80, or 443 for https)."""
    standard = "443" if scheme == "https" else "80"
    return f"{scheme}://{host}/" if str(port) == standard else f"{scheme}://{host}:{port}/"
