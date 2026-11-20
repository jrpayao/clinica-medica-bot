from starlette.requests import Request

from app.core import ip
from app.core.ip import ip_do_cliente


def _req(xff: str | None, host="10.0.0.1") -> Request:
    cabecalhos = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "headers": cabecalhos, "client": (host, 1234)})


def test_sem_proxy_confiavel_ignora_x_forwarded_for(monkeypatch):
    monkeypatch.setattr(ip.settings, "trusted_proxy", False)
    assert ip_do_cliente(_req("1.2.3.4")) == "10.0.0.1"


def test_com_proxy_confiavel_usa_o_ip_acrescentado_pelo_proxy(monkeypatch):
    monkeypatch.setattr(ip.settings, "trusted_proxy", True)
    assert ip_do_cliente(_req("6.6.6.6, 203.0.113.9")) == "203.0.113.9"
    assert ip_do_cliente(_req(None)) == "10.0.0.1"
