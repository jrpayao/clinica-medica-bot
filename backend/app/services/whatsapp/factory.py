"""Factory para instanciar o WhatsAppProvider conforme WHATSAPP_PROVIDER do .env."""

import structlog

from app.core.config import settings
from app.services.whatsapp.evolution import EvolutionProvider
from app.services.whatsapp.provider import WhatsAppProvider
from app.services.whatsapp.uazapi import UazapiProvider

log = structlog.get_logger(__name__)

_PROVIDERS: dict[str, type] = {
    "evolution": EvolutionProvider,
    "uazapi": UazapiProvider,
}


def get_whatsapp_provider() -> WhatsAppProvider:
    """Retorna o provider configurado em WHATSAPP_PROVIDER (default: evolution). Valor inválido gera ValueError."""
    provider_name = settings.whatsapp_provider
    provider_class = _PROVIDERS.get(provider_name)

    if provider_class is None:
        # Cair em silêncio no Evolution mandaria mensagens por um canal que o operador não escolheu
        log.error("whatsapp_provider_desconhecido", provider=provider_name, validos=sorted(_PROVIDERS))
        raise ValueError(f"WHATSAPP_PROVIDER desconhecido: {provider_name!r} (use {' ou '.join(sorted(_PROVIDERS))})")

    return provider_class()
