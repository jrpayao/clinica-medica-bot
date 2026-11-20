import structlog

from app.core.erros import mascarar


_PROFUNDIDADE_MAXIMA = 10


def _mascarar_valor(valor, ancestrais: frozenset[int] = frozenset(), nivel: int = 0):
    if isinstance(valor, str):
        return mascarar(valor)
    if isinstance(valor, BaseException):
        return mascarar(f"{type(valor).__name__}: {valor}")
    if isinstance(valor, dict | list | tuple | set):
        if id(valor) in ancestrais:
            return "[ciclo]"
        if nivel >= _PROFUNDIDADE_MAXIMA:
            return "[profundo]"
        ancestrais = ancestrais | {id(valor)}
        if isinstance(valor, dict):
            return {
                (mascarar(chave) if isinstance(chave, str) else chave): _mascarar_valor(item, ancestrais, nivel + 1)
                for chave, item in valor.items()
            }
        return [_mascarar_valor(item, ancestrais, nivel + 1) for item in valor]
    return valor


def mascarar_dados_pessoais(_logger, _metodo, evento: dict) -> dict:
    """Processador do structlog: mascara CPF, e-mail, telefone, tokens e parametros de SQL nos textos do log (LGPD).

    Desce em dict/lista/tupla (com guarda contra ciclos e profundidade) e converte exceções em texto
    mascarado. Deve rodar DEPOIS de `format_exc_info`, para que o traceback (chave `exception`) já seja
    texto. Nunca levanta: se algo inesperado ocorrer, os valores saem como "[oculto]".
    """
    try:
        ancestrais = frozenset({id(evento)})
        return {
            (mascarar(chave) if isinstance(chave, str) else chave): _mascarar_valor(valor, ancestrais, 1)
            for chave, valor in evento.items()
        }
    except Exception:
        return {chave: (mascarar(valor) if chave == "event" and isinstance(valor, str) else "[oculto]") for chave, valor in evento.items()}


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
