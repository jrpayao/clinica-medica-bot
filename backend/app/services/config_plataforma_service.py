"""Limites de billing persistidos (T170).

Os valores de `settings` são o padrão; o que o ADMIN_GLOBAL grava em `configuracoes_plataforma`
prevalece e é visto por todos os processos (API e workers) e sobrevive a reinícios.
"""

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.config_plataforma import ConfigPlataforma

log = structlog.get_logger(__name__)

CHAVE_LIMITES_BILLING = "billing_limites"


def _padrao() -> dict:
    return {
        "daily_limit_usd": settings.daily_limit_usd,
        "monthly_limit_usd": settings.monthly_limit_usd,
        "alert_threshold_pct": settings.alert_threshold_pct,
    }


async def obter_limites_billing(db: AsyncSession) -> dict:
    """Limites efetivos: padrão do ambiente sobreposto pelo que foi gravado."""
    gravado = (
        await db.execute(select(ConfigPlataforma.valor).where(ConfigPlataforma.chave == CHAVE_LIMITES_BILLING))
    ).scalar_one_or_none()
    return {**_padrao(), **(gravado or {})}


async def salvar_limites_billing(
    db: AsyncSession,
    daily_limit_usd: float | None = None,
    monthly_limit_usd: float | None = None,
    alert_threshold_pct: int | None = None,
) -> dict:
    """Grava só os campos informados (upsert) e devolve os limites efetivos."""
    novos = {
        chave: valor
        for chave, valor in (
            ("daily_limit_usd", daily_limit_usd),
            ("monthly_limit_usd", monthly_limit_usd),
            ("alert_threshold_pct", alert_threshold_pct),
        )
        if valor is not None
    }
    atual = await obter_limites_billing(db)
    atual.update(novos)
    await db.execute(
        insert(ConfigPlataforma)
        .values(chave=CHAVE_LIMITES_BILLING, valor=atual)
        .on_conflict_do_update(index_elements=["chave"], set_={"valor": atual})
    )
    await db.flush()
    log.info("billing_limites_gravados", **atual)
    return atual
