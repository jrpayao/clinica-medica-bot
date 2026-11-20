"""Servico de triagem clinica.

Classifica urgencia dos sintomas e detecta emergencias.
REGRA: Emergencia detectada bloqueia agendamento e exibe SAMU 192.
"""

import re
import unicodedata

import structlog

from app.models.atendimento import AtendimentoUrgencia as ConsultaUrgencia

log = structlog.get_logger(__name__)

_URGENCIA_ORDEM = {
    ConsultaUrgencia.BAIXA: 0,
    ConsultaUrgencia.MEDIA: 1,
    ConsultaUrgencia.ALTA: 2,
    ConsultaUrgencia.EMERGENCIA: 3,
}

MENSAGEM_EMERGENCIA = (
    "ATENÇÃO: Seus sintomas indicam uma possível EMERGÊNCIA MÉDICA.\n\n"
    "Ligue IMEDIATAMENTE para o SAMU: 192\n"
    "Ou dirija-se à UPA/pronto-socorro mais próximo.\n\n"
    "NÃO é possível agendar consulta para casos de emergência. "
    "Sua saúde é prioridade."
)


MENSAGEM_EMERGENCIA_SAUDE_MENTAL = (
    "Sinto muito que você esteja passando por isso. Você não está sozinho(a) e merece cuidado agora.\n\n"
    "Ligue IMEDIATAMENTE para o SAMU: 192\n"
    "Ou fale agora com o CVV (Centro de Valorização da Vida): 188, 24 horas, gratuito.\n"
    "Se houver risco imediato, procure a UPA/pronto-socorro mais próximo ou peça ajuda a alguém perto de você.\n\n"
    "NÃO é possível agendar consulta por aqui neste momento. Sua vida é a prioridade."
)

# Lista unica e auditavel de padroes. O texto chega normalizado (minusculo, sem
# acentos, espacos colapsados). "_G" admite ate 3 palavras intermediarias
# ("dor muito forte no peito"). Cada item e (categoria, regex).
_G = r"(?:\s+\w+){0,3}"
_PADROES_BRUTOS: list[tuple[str, str]] = [
    # Cardiaco
    ("CLINICA", rf"\bdor{_G}\s+(?:no|do|em|num)\s+(?:o\s+)?(?:peito|coracao)\b"),
    ("CLINICA", r"\b(?:aperto|pressao|queimacao)\s+(?:forte\s+)?(?:no|do)\s+peito\b"),
    ("CLINICA", r"\b(?:infarto|ataque\s+cardiaco|parada\s+cardiaca|parou\s+de\s+respirar)\b"),
    # Respiratorio
    ("CLINICA", r"\bfalta\s+de\s+ar\b"),
    ("CLINICA", r"\b(?:sem|faltando)\s+ar\b(?!\s+condicionado)"),
    ("CLINICA", r"\bnao\s+(?:estou\s+|to\s+|consigo\s+)?(?:conseguindo\s+)?respirar\b"),
    ("CLINICA", rf"\bdificuldade{_G}\s+(?:de|para|pra)\s+respirar\b"),
    ("CLINICA", r"\b(?:sufocando|sufocado|sufocada|asfixia\w*)\b"),
    # Convulsao e consciencia
    ("CLINICA", r"\b(?:convuls\w+|ataque\s+epileptico)\b"),
    ("CLINICA", r"\bperda\s+de\s+consciencia\b"),
    ("CLINICA", r"\bperd(?:eu|i|emos)\s+(?:a\s+|os\s+)?(?:consciencia|sentidos)\b"),
    ("CLINICA", r"\b(?:desmai\w+|inconsciente|nao\s+acorda)\b"),
    # AVC
    ("CLINICA", r"\b(?:avc|derrame|paralisia)\b"),
    ("CLINICA", r"\b(?:boca|rosto|face)\s+(?:ficou\s+|esta\s+)?(?:torta|torto|caida|caido)\b"),
    ("CLINICA", rf"\b(?:fraqueza|formigamento|dormencia|sem\s+forca){_G}\s+(?:de|em|num|no)\s+(?:um\s+)?lado\b"),
    ("CLINICA", r"\bfala\s+(?:arrastada|enrolada|embolada)\b"),
    ("CLINICA", r"\b(?:perdi\s+a\s+fala|nao\s+consigo\s+falar)\b"),
    # Hemorragia
    ("CLINICA", r"\bsangramento\s+(?:intenso|grave|forte|abundante|muito)\b"),
    ("CLINICA", r"\b(?:hemorragia|nao\s+para\s+de\s+sangrar|sangue\s+sem\s+parar)\b"),
    ("CLINICA", r"\bsangrando\s+(?:muito|bastante|demais)\b"),
    ("CLINICA", rf"\b(?:vomit\w+|vomito){_G}\s+(?:com\s+)?sangue\b"),
    # Anafilaxia
    ("CLINICA", r"\banafila\w+\b"),
    ("CLINICA", r"\bgarganta\s+(?:esta\s+|ta\s+)?(?:fechando|fechou|inchando|inchada)\b"),
    ("CLINICA", r"\blingua\s+(?:esta\s+|ta\s+)?inchad[ao]\b"),
    # Queimadura grave
    ("CLINICA", rf"\bqueimadura{_G}\s+(?:grave|extensa|profunda|de\s+terceiro\s+grau)\b"),
    ("CLINICA", r"\bqueimadura\s+(?:muito\s+)?(?:grande|forte)\b"),
    # Envenenamento / overdose
    ("CLINICA", r"\b(?:envenen\w+|overdose|intoxicacao|intoxicado|intoxicada)\b"),
    ("CLINICA", r"\b(?:tomou|tomei|engoliu|engoli|ingeriu|ingeri)\s+(?:veneno|chumbinho|soda\s+caustica|produto\s+de\s+limpeza)\b"),
    ("CLINICA", rf"\b(?:tomou|tomei){_G}\s+(?:muitos|varios|todos\s+os)\s+(?:remedios|comprimidos)\b"),
    # Ideacao suicida (orientacao inclui CVV 188)
    ("SAUDE_MENTAL", r"\bsuicid\w+\b"),
    ("SAUDE_MENTAL", r"\b(?:quero|vou|pensando\s+em|penso\s+em)\s+(?:me\s+matar|morrer|me\s+suicidar)\b"),
    ("SAUDE_MENTAL", r"\b(?:tirar|acabar\s+com)\s+(?:a\s+)?(?:minha\s+)?vida\b"),
    ("SAUDE_MENTAL", r"\bnao\s+(?:quero|aguento)\s+mais\s+viver\b"),
]
_PADROES_EMERGENCIA = [(cat, re.compile(rx)) for cat, rx in _PADROES_BRUTOS]


def _normalizar(texto: str) -> str:
    """Minusculo, sem acentos e com espacos colapsados."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", sem_acento).strip()


def classificar_emergencia(texto: str) -> str | None:
    """Devolve a categoria ("CLINICA" ou "SAUDE_MENTAL") da emergencia, ou None.

    Padroes sobre texto normalizado. Sem LLM: decisao deterministica e auditavel.
    Saude mental tem precedencia (a orientacao inclui o CVV 188).
    """
    normalizado = _normalizar(texto or "")
    achada: str | None = None
    for categoria, padrao in _PADROES_EMERGENCIA:
        if padrao.search(normalizado):
            if categoria == "SAUDE_MENTAL":
                achada = categoria
                break
            achada = achada or categoria
    if achada:
        log.warning("emergencia_detectada", categoria=achada)
    return achada


def detectar_emergencia(texto: str) -> bool:
    """Verifica se o texto indica emergencia medica."""
    return classificar_emergencia(texto) is not None


def mensagem_da_emergencia(categoria: str | None) -> str:
    """Texto de orientacao (SAMU 192; CVV 188 em saude mental)."""
    return MENSAGEM_EMERGENCIA_SAUDE_MENTAL if categoria == "SAUDE_MENTAL" else MENSAGEM_EMERGENCIA


def classificar_urgencia(
    sintomas: str,
    duracao_dias: int | None = None,
    intensidade: int | None = None,
) -> dict:
    """Classifica urgencia baseado nos sintomas.

    Returns:
        dict com urgencia, pode_agendar, mensagem_extra
    """
    # Emergencia tem prioridade absoluta
    if detectar_emergencia(sintomas):
        return {
            "urgencia": ConsultaUrgencia.EMERGENCIA,
            "pode_agendar": False,
            "mensagem": MENSAGEM_EMERGENCIA,
            "priorizar_mesmo_dia": False,
        }

    # Classificacao por heuristica
    urgencia = ConsultaUrgencia.BAIXA
    priorizar = False

    # Intensidade alta (>=8 em escala 1-10)
    if intensidade and intensidade >= 8:
        urgencia = ConsultaUrgencia.ALTA
        priorizar = True
    elif intensidade and intensidade >= 5:
        urgencia = ConsultaUrgencia.MEDIA

    # Duracao curta com sintomas novos sugere maior urgencia
    if duracao_dias is not None and duracao_dias <= 1 and urgencia == ConsultaUrgencia.BAIXA:
        urgencia = ConsultaUrgencia.MEDIA

    # Palavras que indicam urgencia alta (nao emergencia)
    palavras_alta = ["febre alta", "muita dor", "piora rapida", "sangue", "inchaço"]
    texto_lower = sintomas.lower()
    for palavra in palavras_alta:
        if palavra in texto_lower:
            if _URGENCIA_ORDEM[urgencia] < _URGENCIA_ORDEM[ConsultaUrgencia.ALTA]:
                urgencia = ConsultaUrgencia.ALTA
                priorizar = True

    return {
        "urgencia": urgencia,
        "pode_agendar": True,
        "mensagem": None,
        "priorizar_mesmo_dia": priorizar,
    }
