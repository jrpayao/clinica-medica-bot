"""Escalas validadas com pontuação fixa (T176). Puro: sem banco, sem LLM.

As escalas apoiam o médico; nunca são diagnóstico. A pontuação é código determinístico.
Textos em pt-BR: PHQ-9 e GAD-7 (tradução brasileira dos questionários PHQ) e ASRS v1.1 Parte A
(versão brasileira de Mattos et al.).
"""

from dataclasses import dataclass

NOTA_FIXA = "Instrumento de apoio; não constitui diagnóstico."

_FREQ_2_SEMANAS = [
    {"valor": 0, "texto": "Nenhuma vez"},
    {"valor": 1, "texto": "Vários dias"},
    {"valor": 2, "texto": "Mais da metade dos dias"},
    {"valor": 3, "texto": "Quase todos os dias"},
]
_FREQ_ASRS = [
    {"valor": 0, "texto": "Nunca"},
    {"valor": 1, "texto": "Raramente"},
    {"valor": 2, "texto": "Algumas vezes"},
    {"valor": 3, "texto": "Frequentemente"},
    {"valor": 4, "texto": "Muito frequentemente"},
]

_DEFINICOES: dict[str, dict] = {
    "PHQ9": {
        "codigo": "PHQ9",
        "titulo": "PHQ-9 — Questionário sobre a saúde do paciente (humor)",
        "instrucao": "Nas últimas 2 semanas, com que frequência você foi incomodado(a) por qualquer um dos problemas abaixo?",
        "itens": [
            "Pouco interesse ou pouco prazer em fazer as coisas",
            "Se sentir para baixo, deprimido(a) ou sem perspectiva",
            "Dificuldade para pegar no sono ou permanecer dormindo, ou dormir mais do que de costume",
            "Se sentir cansado(a) ou com pouca energia",
            "Falta de apetite ou comendo demais",
            "Se sentir mal consigo mesmo(a), ou achar que você é um fracasso ou que decepcionou sua família ou você mesmo(a)",
            "Dificuldade para se concentrar nas coisas, como ler o jornal ou ver televisão",
            "Lentidão para se movimentar ou falar, a ponto de outras pessoas perceberem, ou o oposto: estar tão agitado(a) ou irrequieto(a) que você fica andando de um lado para o outro muito mais do que de costume",
            "Pensar em se ferir de alguma maneira ou que seria melhor estar morto(a)",
        ],
        "opcoes": _FREQ_2_SEMANAS,
    },
    "GAD7": {
        "codigo": "GAD7",
        "titulo": "GAD-7 — Transtorno de ansiedade generalizada",
        "instrucao": "Nas últimas 2 semanas, com que frequência você foi incomodado(a) por qualquer um dos problemas abaixo?",
        "itens": [
            "Sentir-se nervoso(a), ansioso(a) ou muito tenso(a)",
            "Não ser capaz de impedir ou de controlar as preocupações",
            "Preocupar-se muito com diversas coisas",
            "Dificuldade para relaxar",
            "Ficar tão agitado(a) que se torna difícil permanecer sentado(a)",
            "Ficar facilmente aborrecido(a) ou irritado(a)",
            "Sentir medo como se algo horrível fosse acontecer",
        ],
        "opcoes": _FREQ_2_SEMANAS,
    },
    "ASRS6": {
        "codigo": "ASRS6",
        "titulo": "ASRS v1.1 — Rastreio de TDAH em adultos (Parte A)",
        "instrucao": "Nos últimos 6 meses, com que frequência você vivenciou cada uma das situações abaixo?",
        "itens": [
            "Com que frequência você tem dificuldade para terminar os detalhes finais de um projeto, depois de ter feito as partes mais difíceis?",
            "Com que frequência você tem dificuldade para fazer as coisas de forma organizada quando tem que fazer uma tarefa que exige organização?",
            "Com que frequência você tem problemas para lembrar de compromissos ou obrigações?",
            "Quando você tem uma tarefa que exige muito raciocínio, com que frequência você evita ou adia o início?",
            "Com que frequência você se mexe ou balança as mãos ou os pés quando precisa ficar sentado(a) por muito tempo?",
            'Com que frequência você se sente ativo(a) demais e na obrigação de fazer coisas, como se estivesse "ligado(a) a um motor"?',
        ],
        "opcoes": _FREQ_ASRS,
    },
}

_MAXIMO = {"PHQ9": 3, "GAD7": 3, "ASRS6": 4}

_FAIXAS_PHQ9 = [(4, "mínima"), (9, "leve"), (14, "moderada"), (19, "moderadamente grave"), (27, "grave")]
_FAIXAS_GAD7 = [(4, "mínima"), (9, "leve"), (14, "moderada"), (21, "grave")]


@dataclass(frozen=True)
class ResultadoEscala:
    codigo: str
    pontuacao: int
    faixa: str
    risco: bool
    itens_marcados: int | None
    nota: str = NOTA_FIXA


def definicoes() -> list[dict]:
    """Definições das escalas, na ordem de apresentação."""
    return [dict(d, itens=list(d["itens"]), opcoes=[dict(o) for o in d["opcoes"]]) for d in _DEFINICOES.values()]


def codigo_valido(codigo: str) -> bool:
    return codigo in _DEFINICOES


def _faixa(total: int, faixas: list[tuple[int, str]]) -> str:
    return next(nome for limite, nome in faixas if total <= limite)


def pontuar(codigo: str, respostas: list[int]) -> ResultadoEscala:
    """Pontua uma escala. ValueError se o código, o tamanho ou algum valor for inválido."""
    if codigo not in _DEFINICOES:
        raise ValueError(f"Escala desconhecida: {codigo}")
    esperado = len(_DEFINICOES[codigo]["itens"])
    if not isinstance(respostas, list) or len(respostas) != esperado:
        raise ValueError(f"{codigo} exige {esperado} respostas")
    maximo = _MAXIMO[codigo]
    for valor in respostas:
        if isinstance(valor, bool) or not isinstance(valor, int) or not 0 <= valor <= maximo:
            raise ValueError(f"Cada resposta de {codigo} deve ser um inteiro de 0 a {maximo}")
    total = sum(respostas)
    if codigo == "PHQ9":
        return ResultadoEscala(codigo, total, _faixa(total, _FAIXAS_PHQ9), respostas[8] > 0, None)
    if codigo == "GAD7":
        return ResultadoEscala(codigo, total, _faixa(total, _FAIXAS_GAD7), False, None)
    marcados = sum(1 for i, v in enumerate(respostas) if v >= (2 if i < 3 else 3))
    faixa = "rastreio positivo" if marcados >= 4 else "rastreio negativo"
    return ResultadoEscala(codigo, total, faixa, False, marcados)
