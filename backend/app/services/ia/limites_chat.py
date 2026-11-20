"""Limites do chat publico: taxa por sessao/IP e lock por sessao no Redis.

Falha de Redis nao derruba o chat: os limites ficam sem efeito (fail-open) e o erro e logado.
"""

import asyncio
import uuid

import structlog

from app.core.config import settings

log = structlog.get_logger(__name__)

MSG_LIMITE_MENSAGENS = (
    "Você enviou muitas mensagens em pouco tempo. Aguarde um pouco ou fale com a recepção da clínica."
)
MSG_MENSAGEM_LONGA = (
    "Sua mensagem ficou muito longa. Pode resumir em poucas linhas, por favor?"
)
MSG_SESSAO_OCUPADA = "Ainda estou processando a sua mensagem anterior. Envie de novo em instantes, por favor."
MSG_LLM_TIMEOUT = "Estou demorando mais que o normal para responder. Pode enviar sua mensagem de novo, por favor?"

_HORA = 3600


async def contar_na_janela(redis, chave: str, janela: int = _HORA) -> int:
    """Incrementa o contador da chave (janela fixa) e devolve o total; 0 se o Redis falhar."""
    try:
        # INCR + EXPIRE NX na mesma transação: a chave nunca fica sem TTL se o processo cair no meio
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(chave)
            pipe.expire(chave, janela, nx=True)
            total, _ = await pipe.execute()
        if not isinstance(total, int):
            return 0
        return total
    except Exception as erro:
        log.warning("limite_chat_redis_indisponivel", erro=str(erro)[:200])
        return 0


async def mensagens_excedidas(redis, session_token: str) -> bool:
    total = await contar_na_janela(redis, f"chat:rate:msg:{session_token}")
    return total > settings.chat_mensagens_por_hora


async def sessoes_excedidas(redis, ip: str) -> bool:
    total = await contar_na_janela(redis, f"chat:rate:sessao:{ip}")
    return total > settings.chat_sessoes_por_hora_por_ip


class LockDaSessao:
    """Lock por sessao (SET NX com TTL curto): serializa mensagens da mesma conversa."""

    def __init__(self, redis, session_token: str) -> None:
        self._redis = redis
        self._chave = f"chat:lock:{session_token}"
        self._dono = uuid.uuid4().hex
        self.adquirido = False

    async def adquirir(self) -> bool:
        prazo = asyncio.get_running_loop().time() + settings.chat_lock_espera_segundos
        while True:
            try:
                ok = await self._redis.set(
                    self._chave, self._dono, nx=True, ex=settings.chat_lock_ttl_segundos
                )
            except Exception as erro:
                log.warning("lock_chat_redis_indisponivel", erro=str(erro)[:200])
                return True  # fail-open: sem Redis a sessao tambem nao existe
            if ok:
                self.adquirido = True
                return True
            if asyncio.get_running_loop().time() >= prazo:
                return False
            await asyncio.sleep(0.1)

    async def liberar(self) -> None:
        if not self.adquirido:
            return
        try:
            if await self._redis.get(self._chave) == self._dono:
                await self._redis.delete(self._chave)
        except Exception as erro:
            log.warning("lock_chat_nao_liberado", erro=str(erro)[:200])
        self.adquirido = False
