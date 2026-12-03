"""Runtime network guard (PLAN.md R11): the agent process may only talk to localhost.

`install()` patches socket connect/sendto so any non-loopback destination raises NetworkBlocked *before*
a packet is sent. `audit()` lists this process's open connections so reports can prove zero external traffic.
"""

from __future__ import annotations

import ipaddress
import socket

import psutil


class NetworkBlocked(PermissionError):
    pass


_installed = False
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex
_orig_sendto = socket.socket.sendto


def _is_loopback(address: object) -> bool:
    if isinstance(address, (tuple, list)) and address:
        host = address[0]
    else:
        # AF_UNIX paths etc. are local by definition
        return True
    if isinstance(host, bytes):
        host = host.decode(errors="replace")
    host = str(host)
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False  # any other hostname is refused without resolving it


def _guard(address: object) -> None:
    if not _is_loopback(address):
        raise NetworkBlocked(f"network guard: non-localhost destination refused: {address!r}")


def _connect(self: socket.socket, address: object) -> None:
    _guard(address)
    return _orig_connect(self, address)


def _connect_ex(self: socket.socket, address: object) -> int:
    _guard(address)
    return _orig_connect_ex(self, address)


def _sendto(self: socket.socket, *args: object) -> int:
    _guard(args[-1])
    return _orig_sendto(self, *args)


def install() -> None:
    global _installed
    if _installed:
        return
    socket.socket.connect = _connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _connect_ex  # type: ignore[method-assign]
    socket.socket.sendto = _sendto  # type: ignore[method-assign]
    _installed = True


def is_installed() -> bool:
    return _installed


def audit(pid: int | None = None) -> list[dict]:
    """Return non-loopback connections of the given process (default: this one). Empty list = clean."""
    proc = psutil.Process(pid)
    bad = []
    for c in proc.net_connections(kind="inet"):
        if c.raddr and not ipaddress.ip_address(c.raddr.ip).is_loopback:
            bad.append({"laddr": f"{c.laddr.ip}:{c.laddr.port}", "raddr": f"{c.raddr.ip}:{c.raddr.port}", "status": c.status})
    return bad
