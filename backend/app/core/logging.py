import structlog

from app.core.erros import mascarar


def _mascarar_valor(valor):
    if isinstance(valor, str):
        return mascarar(valor)
    if isinstance(valor, BaseException):
        return mascarar(f"{type(valor).__name__}: {valor}")
    if isinstance(valor, dict):
        return {chave: _mascarar_valor(item) for chave, item in valor.items()}
    if isinstance(valor, list | tuple | set):
        return [_mascarar_valor(item) for item in valor]
    return valor


def mascarar_dados_pessoais(_logger, _metodo, evento: dict) -> dict:
    """Processador do structlog: mascara CPF, e-mail, telefone, tokens e parametros de SQL nos textos do log (LGPD).

    Desce em dict/lista/tupla e converte exceções em texto mascarado. Deve rodar DEPOIS de
    `format_exc_info`, para que o traceback (chave `exception`) já seja texto quando chegar aqui.
    """
    return {chave: _mascarar_valor(valor) for chave, valor in evento.items()}


def setup_logging(debug: bool = False) -> None:
    """Configura structlog para logging estruturado."""
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.dev.set_exc_info,
            structlog.processors.format_exc_info,
            mascarar_dados_pessoais,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer() if debug else structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            structlog.stdlib.NAME_TO_LEVEL["debug" if debug else "info"]
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
