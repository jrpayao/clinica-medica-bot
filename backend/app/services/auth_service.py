import hashlib
import hmac
import secrets

import redis.asyncio as aioredis
import structlog
from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    verify_password,
    verify_token,
)
from app.models.cliente import Cliente
from app.models.usuario import Usuario
from app.services import mensageria, sessao_token
from app.services.ia.limites_chat import contar_na_janela

log = structlog.get_logger(__name__)

CODIGO_TTL = 300  # 5 minutos
CODIGO_MAX_TENTATIVAS = 5
PEDIDOS_POR_JANELA = 3
PEDIDOS_JANELA = 15 * 60  # 15 minutos
PREFIXO_SUB_PACIENTE = "cliente:"

MSG_PEDIDO = "Se o CPF estiver cadastrado nesta unidade, enviamos um código por WhatsApp."
MSG_CODIGO_INVALIDO = "Código inválido ou expirado. Peça um novo código."


def hash_codigo(codigo: str, estabelecimento_id: int, cpf: str) -> str:
    """HMAC do código (chave do servidor + unidade + CPF): o Redis nunca guarda o código em claro."""
    return hmac.new(
        settings.secret_key.encode(),
        f"{estabelecimento_id}:{cpf}:{codigo}".encode(),
        hashlib.sha256,
    ).hexdigest()


def sub_do_paciente(cliente_id: int) -> str:
    return f"{PREFIXO_SUB_PACIENTE}{cliente_id}"


def cliente_id_do_sub(sub: object) -> int | None:
    """`cliente:<id>` -> id; qualquer outro formato (inclusive o antigo, com CPF) -> None."""
    texto = str(sub or "")
    if not texto.startswith(PREFIXO_SUB_PACIENTE):
        return None
    numero = texto[len(PREFIXO_SUB_PACIENTE):]
    return int(numero) if numero.isdigit() else None


async def _enviar_codigo(telefone: str, mensagem: str, instancia: str | None = None) -> None:
    """Envio do código; roda depois da resposta e nunca propaga erro (nada de log do texto)."""
    try:
        enviado = await mensageria.enviar_whatsapp(telefone, mensagem, instancia=instancia)
    except Exception as erro:
        log.warning("login_codigo_envio_falhou", erro=type(erro).__name__)
        return
    log.info("login_codigo_enviado", enviado=bool(enviado))


class AuthService:
    def __init__(self, db: AsyncSession, redis: aioredis.Redis) -> None:
        self.db = db
        self.redis = redis

    async def _cliente_da_unidade(self, cpf: str, estabelecimento_id: int) -> Cliente | None:
        return (
            await self.db.execute(
                select(Cliente).where(
                    Cliente.cpf == cpf,
                    Cliente.estabelecimento_id == estabelecimento_id,
                    Cliente.ativo == True,  # noqa: E712
                )
            )
        ).scalar_one_or_none()

    async def solicitar_codigo_sms(
        self, cpf: str, estabelecimento_id: int, background: BackgroundTasks | None = None
    ) -> dict[str, str | int]:
        """Envia por WhatsApp o código de 6 dígitos ao telefone do cadastro.

        A resposta é a mesma para CPF cadastrado ou não (não revela existência) e nunca traz o
        código. Limite: 3 pedidos por CPF/unidade a cada 15 minutos, contados também para CPF
        desconhecido. Não cadastra ninguém: paciente nasce pelo chat ou pela recepção.
        """
        total = await contar_na_janela(
            self.redis, f"login:rate:{estabelecimento_id}:{cpf}", PEDIDOS_JANELA
        )
        if total > PEDIDOS_POR_JANELA:
            log.warning("login_codigo_limite_atingido", estabelecimento_id=estabelecimento_id)
            raise RateLimitError("Muitos pedidos de código. Aguarde alguns minutos e tente de novo.")

        resposta: dict[str, str | int] = {"mensagem": MSG_PEDIDO, "ttl_segundos": CODIGO_TTL}

        cliente = await self._cliente_da_unidade(cpf, estabelecimento_id)
        codigo = f"{secrets.randbelow(1000000):06d}"
        destinatario = (
            cliente.telefone
            if cliente is not None and mensageria.normalizar_telefone(cliente.telefone) is not None
            else None
        )
        # Mesmo trabalho (hash + escrita no Redis) para CPF cadastrado ou não, e o envio pelo
        # WhatsApp fica fora do caminho da requisição: o tempo de resposta não revela o cadastro.
        if destinatario is not None:
            chave = f"login:codigo:{estabelecimento_id}:{cpf}"
            chave_tentativas = f"login:tentativas:{estabelecimento_id}:{cpf}"
        else:
            chave = f"login:isca:{estabelecimento_id}:{cpf}"
            chave_tentativas = f"login:isca:tentativas:{estabelecimento_id}:{cpf}"
        await self.redis.set(chave, hash_codigo(codigo, estabelecimento_id, cpf), ex=CODIGO_TTL)
        await self.redis.delete(chave_tentativas)

        if destinatario is None:
            log.info("login_codigo_sem_destinatario", estabelecimento_id=estabelecimento_id)
            return resposta

        mensagem = f"Seu código de acesso é {codigo}. Vale por 5 minutos. Não compartilhe com ninguém."
        instancia = await mensageria.instancia_da_unidade(self.db, estabelecimento_id)
        if background is not None:
            background.add_task(_enviar_codigo, destinatario, mensagem, instancia)
        else:
            await _enviar_codigo(destinatario, mensagem, instancia)
        return resposta

    async def verificar_codigo_sms(self, cpf: str, estabelecimento_id: int, codigo: str) -> dict[str, str]:
        """Confere o código (até 5 tentativas) e devolve os tokens do paciente.

        CPF desconhecido, código expirado e código errado têm a mesma resposta.
        """
        chave = f"login:codigo:{estabelecimento_id}:{cpf}"
        chave_tentativas = f"login:tentativas:{estabelecimento_id}:{cpf}"

        esperado = await self.redis.get(chave)
        if not esperado:
            log.warning("login_codigo_inexistente", estabelecimento_id=estabelecimento_id)
            raise CodigoInvalidoError(MSG_CODIGO_INVALIDO)

        tentativas = await contar_na_janela(self.redis, chave_tentativas, CODIGO_TTL)
        if tentativas > CODIGO_MAX_TENTATIVAS:
            await self.redis.delete(chave, chave_tentativas)
            raise CodigoInvalidoError(MSG_CODIGO_INVALIDO)

        if not hmac.compare_digest(str(esperado), hash_codigo(codigo, estabelecimento_id, cpf)):
            log.warning("login_codigo_incorreto", estabelecimento_id=estabelecimento_id, tentativa=tentativas)
            if tentativas >= CODIGO_MAX_TENTATIVAS:
                await self.redis.delete(chave, chave_tentativas)
            raise CodigoInvalidoError(MSG_CODIGO_INVALIDO)

        # Consumo atômico: de duas verificações simultâneas com o código certo, só uma o leva
        consumido = await self.redis.getdel(chave)
        await self.redis.delete(chave_tentativas)
        if consumido is None or not hmac.compare_digest(str(consumido), str(esperado)):
            raise CodigoInvalidoError(MSG_CODIGO_INVALIDO)

        cliente = await self._cliente_da_unidade(cpf, estabelecimento_id)
        if cliente is None:
            raise CodigoInvalidoError(MSG_CODIGO_INVALIDO)

        sub = sub_do_paciente(cliente.id)
        token_data: dict[str, str | int] = {
            "sub": sub,
            "role": "PACIENTE_EXTERNO",
            "estabelecimento_id": cliente.estabelecimento_id,
            "tv": await sessao_token.versao_atual(self.redis, sub),
        }

        log.info("login_paciente_sucesso", cliente_id=cliente.id)

        return {
            "access_token": create_access_token(token_data),
            "refresh_token": create_refresh_token(token_data),
            "token_type": "bearer",
        }

    async def login_interno(self, email: str, senha: str) -> dict[str, str]:
        """Autentica usuario interno (recepcionista, medico, admin) via email + senha."""
        result = await self.db.execute(
            select(Usuario).where(Usuario.email == email, Usuario.ativo == True)  # noqa: E712
        )
        usuario = result.scalar_one_or_none()

        if not usuario or not verify_password(senha, usuario.senha_hash):
            log.warning("login_interno_falhou", email=email)
            raise CredenciaisInvalidasError("Email ou senha incorretos")

        token_data: dict[str, str | int] = {
            "sub": str(usuario.id),
            "email": usuario.email,
            "nome": usuario.nome,
            "role": usuario.role.value,
            "tv": await sessao_token.versao_atual(self.redis, str(usuario.id)),
        }

        if usuario.profissional_id:
            token_data["profissional_id"] = usuario.profissional_id

        # ADMIN_GLOBAL opera cross-tenant — sem estabelecimento_id no token base
        if usuario.estabelecimento_id is not None:
            token_data["estabelecimento_id"] = usuario.estabelecimento_id

        access_token = create_access_token(token_data)
        refresh_token = create_refresh_token(token_data)

        log.info("login_interno_sucesso", email=email, role=usuario.role.value)

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
        }

    async def renovar_token(self, refresh_token_str: str) -> dict[str, str]:
        """Renova o par de tokens, mas só se o dono continua existindo, ativo e na mesma unidade."""
        payload = verify_token(refresh_token_str)

        if payload is None or payload.get("type") != "refresh":
            raise TokenInvalidoError("Refresh token invalido ou expirado")

        if await sessao_token.token_revogado(self.redis, payload):
            raise TokenInvalidoError("Sessao encerrada. Faca login novamente.")

        if payload.get("role") == "PACIENTE_EXTERNO":
            await self._conferir_paciente(payload)
        else:
            await self._conferir_usuario(payload)

        token_data = {
            k: v for k, v in payload.items() if k not in ("exp", "type", "iat")
        }
        token_data["tv"] = await sessao_token.versao_atual(self.redis, str(payload["sub"]))

        return {
            "access_token": create_access_token(token_data),
            "refresh_token": create_refresh_token(token_data),
            "token_type": "bearer",
        }

    async def _conferir_paciente(self, payload: dict) -> None:
        cliente_id = cliente_id_do_sub(payload.get("sub"))
        cliente = None
        if cliente_id is not None:
            cliente = (
                await self.db.execute(select(Cliente).where(Cliente.id == cliente_id))
            ).scalar_one_or_none()
        if (
            cliente is None
            or not cliente.ativo
            or cliente.estabelecimento_id != payload.get("estabelecimento_id")
        ):
            raise TokenInvalidoError("Refresh token invalido ou expirado")

    async def _conferir_usuario(self, payload: dict) -> None:
        sub = str(payload.get("sub") or "")
        usuario = None
        if sub.isdigit():
            usuario = (
                await self.db.execute(select(Usuario).where(Usuario.id == int(sub)))
            ).scalar_one_or_none()
        if usuario is None or not usuario.ativo or usuario.role.value != payload.get("role"):
            raise TokenInvalidoError("Refresh token invalido ou expirado")
        # Equipe da unidade continua na mesma unidade; ADMIN_GLOBAL não tem unidade própria
        if usuario.estabelecimento_id is not None and usuario.estabelecimento_id != payload.get(
            "estabelecimento_id"
        ):
            raise TokenInvalidoError("Refresh token invalido ou expirado")


# Excecoes de dominio
class RateLimitError(Exception):
    pass


class CodigoInvalidoError(Exception):
    pass


class CredenciaisInvalidasError(Exception):
    pass


class TokenInvalidoError(Exception):
    pass
