"""Job Celery para alertas de custo de billing.

Verifica se custo diario atingiu 80% ou 100% do limite.
- 80%: envia alerta de warning
- 100%: envia alerta critico (nao ha roteamento premium a desativar)
"""

from decimal import Decimal

import structlog

from app.core.config import settings
from app.workers.base import executar
from app.workers.celery_app import celery_app

log = structlog.get_logger(__name__)

ALERTA_80_MSG = "ALERTA: Custo de IA atingiu {percentual:.0f}% do limite diario (${custo_atual:.4f} de ${limite:.2f})"
ALERTA_100_MSG = "CRITICO: Custo de IA atingiu {percentual:.0f}% do limite! (${custo_atual:.4f} de ${limite:.2f})"


async def verificar_limites_custo(
    custo_atual: Decimal,
    limite_diario: Decimal,
    limiar_alerta_pct: int | None = None,
) -> dict:
    """Verifica se custo atingiu thresholds de alerta.

    Returns:
        dict com alerta (bool), nivel, mensagem, percentual, acao
    """
    if limite_diario <= 0:
        return {
            "alerta": False,
            "nivel": None,
            "mensagem": None,
            "percentual": 0,
            "acao": None,
        }

    percentual = float(custo_atual / limite_diario * 100)

    if percentual >= 100:
        mensagem = ALERTA_100_MSG.format(
            percentual=percentual,
            custo_atual=custo_atual,
            limite=limite_diario,
        )
        log.critical(
            "billing_limite_atingido",
            percentual=percentual,
            custo_atual=str(custo_atual),
        )
        return {
            "alerta": True,
            "nivel": "critical",
            "mensagem": mensagem,
            "percentual": percentual,
            "acao": "notificar_admin",
        }

    threshold = limiar_alerta_pct if limiar_alerta_pct is not None else settings.alert_threshold_pct
    if percentual >= threshold:
        mensagem = ALERTA_80_MSG.format(
            percentual=percentual,
            custo_atual=custo_atual,
            limite=limite_diario,
        )
        log.warning(
            "billing_alerta_threshold",
            percentual=percentual,
            custo_atual=str(custo_atual),
        )
        return {
            "alerta": True,
            "nivel": "warning",
            "mensagem": mensagem,
            "percentual": percentual,
            "acao": "notificar_admin",
        }

    return {
        "alerta": False,
        "nivel": None,
        "mensagem": None,
        "percentual": percentual,
        "acao": None,
    }


async def avaliar_custo_diario(db) -> dict:
    """Custo de hoje contra os limites persistidos (os que o ADMIN_GLOBAL definiu)."""
    from app.services.config_plataforma_service import obter_limites_billing
    from app.services.ia import billing

    limites = await obter_limites_billing(db)
    resultado = await verificar_limites_custo(
        custo_atual=await billing.obter_custo_diario_total(db),
        limite_diario=Decimal(str(limites["daily_limit_usd"])),
        limiar_alerta_pct=limites["alert_threshold_pct"],
    )
    if resultado["alerta"]:
        log.warning(
            "billing_alerta_disparado",
            nivel=resultado["nivel"],
            mensagem=resultado["mensagem"],
        )
    return resultado


@celery_app.task(name="verificar_billing_diario")
def verificar_billing_diario() -> dict:
    """Task Celery que verifica limites de custo diario.

    Executada periodicamente via beat schedule.
    """
    return executar(lambda db, _redis: avaliar_custo_diario(db))
