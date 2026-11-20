import structlog

from app.core.erros import mascarar


def mascarar_dados_pessoais(_logger, _metodo, evento: dict) -> dict:
    """Processador do structlog: mascara CPF, e-mail, telefone, tokens e parametros de SQL nos textos do log (LGPD)."""
    return {chave: mascarar(valor) if isinstance(valor, str) else valor for chave, valor in evento.items()}


def setup_logging(debug: bool = False) -> None:
    """Configura structlog para logging estruturado."""
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.dev.set_exc_info,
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
