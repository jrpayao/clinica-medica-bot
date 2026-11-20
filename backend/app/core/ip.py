"""IP do cliente, com ou sem proxy reverso confiável."""

from fastapi import Request

from app.core.config import settings


def ip_do_cliente(request: Request) -> str | None:
    """IP de quem fez a requisição.

    Atrás de um proxy (CapRover/Nginx), `request.client.host` é o IP do proxy. Com TRUSTED_PROXY=true
    usa-se o último valor de X-Forwarded-For, o que o PRÓPRIO proxy acrescentou (os anteriores podem ter
    sido forjados pelo cliente). Com TRUSTED_PROXY=false o cabeçalho é ignorado: qualquer um poderia forjá-lo.
    """
    if settings.trusted_proxy:
        encaminhado = request.headers.get("x-forwarded-for", "")
        ultimo = encaminhado.split(",")[-1].strip()
        if ultimo:
            return ultimo
    return request.client.host if request.client else None
