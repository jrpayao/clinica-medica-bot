from httpx import ASGITransport, AsyncClient

from app.main import app


async def test_health_check_returns_ok():
    """GET /health deve retornar {"status": "ok"}."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_health_check_is_public():
    """Health check nao requer autenticacao."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 200


class _SessaoFalsa:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, _consulta):
        return None


async def test_health_ready_ok_com_banco_e_redis(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock

    falso = MagicMock()
    falso.ping = AsyncMock(return_value=True)
    monkeypatch.setattr("app.core.redis.get_redis_client", lambda: falso)
    monkeypatch.setattr("app.core.database.AsyncSessionLocal", _SessaoFalsa)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/health/ready")
    assert r.status_code == 200
    assert r.json()["componentes"]["database"] == "ok"
    assert r.json()["componentes"]["redis"] == "ok"


async def test_health_ready_503_quando_redis_cai(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock

    falso = MagicMock()
    falso.ping = AsyncMock(side_effect=ConnectionError("fora"))
    monkeypatch.setattr("app.core.redis.get_redis_client", lambda: falso)
    monkeypatch.setattr("app.core.database.AsyncSessionLocal", _SessaoFalsa)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["componentes"]["redis"] == "falha"


def test_secret_key_padrao_ou_curta_recusada_fora_do_debug():
    import pytest

    from app.core.config import Settings, validar_configuracao

    with pytest.raises(RuntimeError):
        validar_configuracao(Settings(debug=False, secret_key="change-me-in-production"))
    with pytest.raises(RuntimeError):
        validar_configuracao(Settings(debug=False, secret_key="curta"))
    validar_configuracao(Settings(debug=False, secret_key="x" * 40))
    validar_configuracao(Settings(debug=True, secret_key="change-me-in-production"))
