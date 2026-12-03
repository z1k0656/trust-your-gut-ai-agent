import socket
import threading

import pytest
from tyg.ops import netguard


@pytest.fixture(autouse=True)
def _guard():
    netguard.install()


@pytest.mark.parametrize("addr", [("1.1.1.1", 80), ("8.8.8.8", 53), ("example.com", 443), ("10.0.0.1", 22), ("2606:4700::1111", 443)])
def test_external_destinations_are_refused_before_sending(addr):
    fam = socket.AF_INET6 if ":" in addr[0] else socket.AF_INET
    with socket.socket(fam, socket.SOCK_STREAM) as s:
        with pytest.raises(netguard.NetworkBlocked):
            s.connect(addr)
        with pytest.raises(netguard.NetworkBlocked):
            s.connect_ex(addr)


def test_udp_sendto_external_refused():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s, pytest.raises(netguard.NetworkBlocked):
        s.sendto(b"x", ("8.8.8.8", 53))


def test_create_connection_external_refused():
    with pytest.raises(netguard.NetworkBlocked):
        socket.create_connection(("1.1.1.1", 80), timeout=1)


def test_localhost_allowed():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(2)
    port = srv.getsockname()[1]

    def _accept_two():
        for _ in range(2):
            srv.accept()[0].close()

    t = threading.Thread(target=_accept_two, daemon=True)
    t.start()
    with socket.socket() as s1:
        s1.connect(("127.0.0.1", port))
    with socket.socket() as s2:
        s2.connect(("localhost", port))
    t.join(2)
    srv.close()


def test_audit_runs_and_reports_list():
    assert isinstance(netguard.audit(), list)
