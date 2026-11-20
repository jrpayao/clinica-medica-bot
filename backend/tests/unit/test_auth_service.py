import pytest
from unittest.mock import AsyncMock, MagicMock

from app.services.auth_service import (
    AuthService,
    CredenciaisInvalidasError,
    TokenInvalidoError,
)


@pytest.fixture
def mock_db():
    db = AsyncMock()
    # execute() retorna AsyncMock, mas scalar_one_or_none() e sync no Result
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = None
    db.execute.return_value = result_mock
    savepoint = MagicMock()
    savepoint.__aenter__ = AsyncMock(return_value=None)
    savepoint.__aexit__ = AsyncMock(return_value=False)
    db.begin_nested = MagicMock(return_value=savepoint)
    return db


@pytest.fixture
def mock_redis():
    redis = AsyncMock()
    redis.exists = AsyncMock(return_value=False)
    redis.get = AsyncMock(return_value=None)
    redis.set = AsyncMock(return_value=True)
    redis.delete = AsyncMock(return_value=1)
    return redis


@pytest.fixture
def service(mock_db, mock_redis):
    return AuthService(mock_db, mock_redis)


# ============================================================
# T06: Auth interna JWT
# ============================================================

async def test_login_interno_sucesso(service, mock_db):
    """RF: QUANDO credenciais validas, retornar JWT com role."""
    from app.core.security import hash_password
    from app.models.usuario import UsuarioRole

    usuario_mock = MagicMock()
    usuario_mock.id = 1
    usuario_mock.email = "recep@clinica.com"
    usuario_mock.nome = "Recepcionista Teste"
    usuario_mock.senha_hash = hash_password("senha123")
    usuario_mock.role = UsuarioRole.RECEPCIONISTA
    usuario_mock.profissional_id = None
    usuario_mock.estabelecimento_id = 1
    usuario_mock.ativo = True

    mock_db.execute.return_value.scalar_one_or_none.return_value = usuario_mock

    resultado = await service.login_interno("recep@clinica.com", "senha123")

    assert "access_token" in resultado
    assert "refresh_token" in resultado
    assert resultado["token_type"] == "bearer"

    from app.core.security import verify_token
    payload = verify_token(resultado["access_token"])
    assert payload["role"] == "RECEPCIONISTA"
    assert payload["email"] == "recep@clinica.com"


async def test_login_interno_email_inexistente(service, mock_db):
    """Edge case: email nao cadastrado."""
    mock_db.execute.return_value.scalar_one_or_none.return_value = None

    with pytest.raises(CredenciaisInvalidasError):
        await service.login_interno("naoexiste@clinica.com", "senha123")


async def test_login_interno_senha_incorreta(service, mock_db):
    """Edge case: senha incorreta."""
    from app.core.security import hash_password
    from app.models.usuario import UsuarioRole

    usuario_mock = MagicMock()
    usuario_mock.id = 1
    usuario_mock.email = "admin@clinica.com"
    usuario_mock.nome = "Admin Teste"
    usuario_mock.senha_hash = hash_password("correta123")
    usuario_mock.role = UsuarioRole.ADMIN_ESTABELECIMENTO
    usuario_mock.profissional_id = None
    usuario_mock.estabelecimento_id = 1
    usuario_mock.ativo = True

    mock_db.execute.return_value.scalar_one_or_none.return_value = usuario_mock

    with pytest.raises(CredenciaisInvalidasError):
        await service.login_interno("admin@clinica.com", "errada123")


async def test_login_medico_inclui_profissional_id(service, mock_db):
    """RF: SE role MEDICO, token inclui profissional_id."""
    from app.core.security import hash_password
    from app.models.usuario import UsuarioRole

    usuario_mock = MagicMock()
    usuario_mock.id = 5
    usuario_mock.email = "dr@clinica.com"
    usuario_mock.nome = "Dr. Teste"
    usuario_mock.senha_hash = hash_password("senha123")
    usuario_mock.role = UsuarioRole.MEDICO
    usuario_mock.profissional_id = 10
    usuario_mock.estabelecimento_id = 1
    usuario_mock.ativo = True

    mock_db.execute.return_value.scalar_one_or_none.return_value = usuario_mock

    resultado = await service.login_interno("dr@clinica.com", "senha123")

    from app.core.security import verify_token
    payload = verify_token(resultado["access_token"])
    assert payload["profissional_id"] == 10
    assert payload["role"] == "MEDICO"


async def test_renovar_token_sucesso(service, mock_db):
    """RF: QUANDO refresh token valido e o usuario segue ativo, retornar novo par de tokens."""
    from app.core.security import create_refresh_token, verify_token
    from app.models.usuario import UsuarioRole

    usuario = MagicMock(ativo=True, role=UsuarioRole.RECEPCIONISTA, estabelecimento_id=1)
    mock_db.execute.return_value.scalar_one_or_none.return_value = usuario
    refresh = create_refresh_token({"sub": "1", "role": "RECEPCIONISTA", "estabelecimento_id": 1})

    resultado = await service.renovar_token(refresh)

    assert "access_token" in resultado
    assert "refresh_token" in resultado
    assert verify_token(resultado["access_token"])["tv"] == 0


async def test_renovar_token_de_usuario_inexistente(service, mock_db):
    """Seguranca: refresh de usuario que nao existe mais e recusado."""
    from app.core.security import create_refresh_token

    mock_db.execute.return_value.scalar_one_or_none.return_value = None

    with pytest.raises(TokenInvalidoError):
        await service.renovar_token(create_refresh_token({"sub": "1", "role": "RECEPCIONISTA"}))


async def test_renovar_token_invalido(service):
    """Edge case: refresh token invalido/expirado."""
    with pytest.raises(TokenInvalidoError):
        await service.renovar_token("token.invalido.aqui")


async def test_renovar_token_access_nao_aceito(service):
    """Seguranca: access token nao deve ser aceito como refresh."""
    from app.core.security import create_access_token

    access = create_access_token({"sub": "1", "role": "RECEPCIONISTA"})

    with pytest.raises(TokenInvalidoError):
        await service.renovar_token(access)
