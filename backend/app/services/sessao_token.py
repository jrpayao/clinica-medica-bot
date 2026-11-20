"""Versão de token por usuário/paciente no Redis (revogação imediata).

Todo token emitido leva o claim `tv` (versão vigente do dono). Desativar o usuário ou trocar a
senha incrementa a versão: access e refresh emitidos antes deixam de valer na próxima chamada.
Token sem `tv` conta como versão 0. Se o Redis estiver fora, a checagem é ignorada (fail-open,
com log) para não derrubar a plataforma; a renovação continua conferindo o banco.
"""

import structlog

log = structlog.get_logger(__name__)


def chave_versao(sub: str) -> str:
    return f"auth:tv:{sub}"


async def versao_atual(redis, sub: str) -> int:
    try:
        valor = await redis.get(chave_versao(sub))
        return int(valor) if valor else 0
    except Exception as erro:
        log.warning("versao_token_redis_indisponivel", erro=str(erro)[:200])
        return 0


async def invalidar_tokens(redis, sub: str) -> None:
    """Revoga todos os tokens já emitidos para o dono (desativação, troca de senha)."""
    try:
        await redis.incr(chave_versao(sub))
    except Exception as erro:
        # Não derruba a requisição de quem desativou: o refresh ainda confere o banco
        log.error("invalidar_tokens_falhou", erro=str(erro)[:200])


async def token_revogado(redis, payload: dict) -> bool:
    sub = payload.get("sub")
    if not sub:
        return False
    try:
        valor = await redis.get(chave_versao(str(sub)))
    except Exception as erro:
        log.warning("versao_token_redis_indisponivel", erro=str(erro)[:200])
        return False
    atual = int(valor) if valor else 0
    return int(payload.get("tv") or 0) != atual
