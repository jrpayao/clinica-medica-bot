"""T176 — pontuação determinística das escalas (PHQ-9, GAD-7, ASRS Parte A)."""

import pytest

from app.services import escalas
from app.services.escalas import NOTA_FIXA, pontuar


def _soma(total: int, itens: int, maximo: int = 3) -> list[int]:
    """Distribui `total` entre `itens` respostas, cada uma até `maximo`."""
    respostas = []
    for _ in range(itens):
        v = min(maximo, total)
        respostas.append(v)
        total -= v
    return respostas


@pytest.mark.parametrize(
    ("total", "faixa"),
    [
        (0, "mínima"), (4, "mínima"), (5, "leve"), (9, "leve"), (10, "moderada"), (14, "moderada"),
        (15, "moderadamente grave"), (19, "moderadamente grave"), (20, "grave"), (24, "grave"),
    ],
)
def test_phq9_faixas_nas_fronteiras(total, faixa):
    # item 9 (último) fica em 0 para isolar a faixa
    resp = _soma(total, 8) + [0]
    r = pontuar("PHQ9", resp)
    assert r.pontuacao == total and r.faixa == faixa and r.itens_marcados is None


@pytest.mark.parametrize(
    ("total", "faixa"),
    [(0, "mínima"), (4, "mínima"), (5, "leve"), (9, "leve"), (10, "moderada"), (14, "moderada"), (15, "grave"), (21, "grave")],
)
def test_gad7_faixas_nas_fronteiras(total, faixa):
    r = pontuar("GAD7", _soma(total, 7))
    assert r.pontuacao == total and r.faixa == faixa and r.risco is False


def test_phq9_item9_zero_nao_gera_risco():
    assert pontuar("PHQ9", [3, 3, 3, 3, 3, 3, 3, 3, 0]).risco is False


@pytest.mark.parametrize("valor", [1, 2, 3])
def test_phq9_item9_positivo_gera_risco(valor):
    assert pontuar("PHQ9", [0, 0, 0, 0, 0, 0, 0, 0, valor]).risco is True


def test_asrs_tres_marcados_e_negativo():
    r = pontuar("ASRS6", [2, 2, 2, 0, 0, 0])
    assert r.itens_marcados == 3 and r.faixa == "rastreio negativo" and r.pontuacao == 6


def test_asrs_quatro_marcados_e_positivo():
    r = pontuar("ASRS6", [2, 2, 2, 3, 0, 0])
    assert r.itens_marcados == 4 and r.faixa == "rastreio positivo" and r.pontuacao == 9 and r.risco is False


def test_asrs_limiar_por_grupo_de_itens():
    # itens 1-3: 1 não marca, 2 marca; itens 4-6: 2 não marca, 3 marca
    assert pontuar("ASRS6", [1, 1, 1, 2, 2, 2]).itens_marcados == 0
    assert pontuar("ASRS6", [2, 2, 2, 3, 3, 3]).itens_marcados == 6
    assert pontuar("ASRS6", [1, 1, 1, 3, 3, 3]).itens_marcados == 3
    assert pontuar("ASRS6", [4, 4, 4, 2, 2, 2]).itens_marcados == 3


def test_asrs_aceita_ate_4():
    assert pontuar("ASRS6", [4] * 6).pontuacao == 24


def test_todo_resultado_traz_a_nota_fixa():
    assert NOTA_FIXA == "Instrumento de apoio; não constitui diagnóstico."
    for codigo, n in (("PHQ9", 9), ("GAD7", 7), ("ASRS6", 6)):
        assert pontuar(codigo, [0] * n).nota == NOTA_FIXA


@pytest.mark.parametrize(
    ("codigo", "respostas"),
    [
        ("PHQ9", [0] * 8), ("PHQ9", [0] * 10), ("GAD7", [0] * 6), ("ASRS6", [0] * 7),
        ("PHQ9", [0] * 8 + [4]), ("GAD7", [0] * 6 + [-1]), ("ASRS6", [0] * 5 + [5]),
        ("GAD7", [0] * 6 + [True]), ("GAD7", [0] * 6 + ["1"]), ("GAD7", [0] * 6 + [1.5]),
    ],
)
def test_respostas_invalidas_levantam_valueerror(codigo, respostas):
    with pytest.raises(ValueError):
        pontuar(codigo, respostas)


def test_escala_desconhecida_levanta_keyerror_ou_valueerror():
    with pytest.raises(ValueError):
        pontuar("ISI", [0] * 7)


def test_definicoes_consistentes():
    defs = escalas.definicoes()
    assert [d["codigo"] for d in defs] == ["PHQ9", "GAD7", "ASRS6"]
    assert [len(d["itens"]) for d in defs] == [9, 7, 6]
    for d in defs:
        assert d["titulo"] and d["instrucao"] and d["opcoes"]
        assert all(o["valor"] in range(5) and o["texto"] for o in d["opcoes"])
    assert [o["valor"] for o in defs[2]["opcoes"]] == [0, 1, 2, 3, 4]
    assert defs[0]["instrucao"].startswith("Nas últimas 2 semanas")
    assert defs[2]["instrucao"].startswith("Nos últimos 6 meses")


def test_phq9_maximo_27_e_grave():
    r = pontuar("PHQ9", [3] * 9)
    assert r.pontuacao == 27 and r.faixa == "grave" and r.risco is True
