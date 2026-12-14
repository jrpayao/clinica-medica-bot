"""T175 — categorias PSICOSE e MANIA no detector de risco (fonte unica da triagem)."""

from unittest.mock import AsyncMock

import pytest

from app.services.ia.chat_service import ChatService
from app.services.ia.triagem import (
    MENSAGEM_EMERGENCIA,
    MENSAGEM_EMERGENCIA_SAUDE_MENTAL,
    classificar_emergencia,
    mensagem_da_emergencia,
    orientacao_da_categoria,
)
from tests.fabrica import com_pipeline

PSICOSE_POSITIVOS = [
    "estou ouvindo vozes",
    "Eu ouço vozes o tempo todo",
    "escuto vozes que ninguém escuta",
    "tem vozes que mandam em mim, vozes que falam comigo",
    "as vozes mandam eu fazer coisas",
    "vozes falando comigo à noite",
    "vejo coisas que ninguém vê",
    "estou vendo coisas que mais ninguém vê",
    "acho que estou tendo alucinações",
    "estou alucinando",
    "estão me perseguindo",
    "estão me vigiando pela janela",
    "implantaram um chip na minha cabeça",
    "não ouço vozes mas estou ouvindo vozes agora",
    "não durmo porque ouço vozes",
    "ninguém acredita que ouço vozes",
    "estou sem paz ouvindo vozes",
    "não paro de ouvir vozes",
    "comecei a ouvir vozes",
    "vejo vultos que ninguém vê",
    "comecei a ver vultos que ninguém vê",
    "estou vendo gente que ninguém vê",
]
PSICOSE_NEGATIVOS = [
    "não ouço vozes",
    "não estou ouvindo vozes",
    "nunca ouvi vozes",
    "não tenho alucinações",
    "sem alucinações",
    "não vejo coisas que ninguém vê",
    "não estou tendo alucinações",
    "não vejo vultos que ninguém vê",
    "gosto de ouvir vozes de cantores",
    "vejo muita gente na rua",
    "vozes",
    "gosto de ouvir vozes de cantores",
    "estou perseguindo o sonho de ser médico",
    "perseguindo meus objetivos",
    "escuto vozes da TV ligada",
    "o filme é alucinante",
    "dor de cabeça e insônia",
]
MANIA_POSITIVOS = [
    "não durmo há 4 dias e não sinto sono",
    "não durmo há três dias e estou cheio de energia",
    "estou cheia de energia, sem dormir há 5 dias",
    "pensamentos acelerados e não consigo parar",
    "meus pensamentos muito acelerados, não consigo parar",
    "gastei tudo, não durmo há 3 dias",
    "gastei todo o dinheiro de uma vez e estou sem dormir há 4 noites",
    "me sinto invencível",
    "me sinto escolhido por Deus",
    "estou sem dormir há 4 dias, sem sono nenhum",
    "não durmo há 4 dias e estou sem nenhum sono",
]
MANIA_NEGATIVOS = [
    "não durmo direito",
    "não durmo bem ultimamente",
    "gastei tudo no shopping",
    "gastei todo o dinheiro da reforma",
    "meus pensamentos estão confusos",
    "não tenho pensamentos acelerados",
    "estou cheio de energia depois da academia",
    "não durmo há 2 dias por causa do plantão",
]


@pytest.mark.parametrize("texto", PSICOSE_POSITIVOS)
def test_psicose_detectada(texto):
    assert classificar_emergencia(texto) == "PSICOSE"


@pytest.mark.parametrize("texto", PSICOSE_NEGATIVOS)
def test_psicose_nao_detecta_negados_e_idiomas(texto):
    assert classificar_emergencia(texto) is None


@pytest.mark.parametrize("texto", MANIA_POSITIVOS)
def test_mania_detectada(texto):
    assert classificar_emergencia(texto) == "MANIA"


@pytest.mark.parametrize("texto", MANIA_NEGATIVOS)
def test_mania_nao_detecta_benignos(texto):
    assert classificar_emergencia(texto) is None


def test_precedencia_saude_mental_sobre_psicose_e_mania():
    assert classificar_emergencia("ouço vozes e quero me matar") == "SAUDE_MENTAL"
    assert classificar_emergencia("me sinto invencível e quero morrer") == "SAUDE_MENTAL"


def test_orientacao_por_categoria():
    assert orientacao_da_categoria("CLINICA") == MENSAGEM_EMERGENCIA
    assert orientacao_da_categoria("SAUDE_MENTAL") == MENSAGEM_EMERGENCIA_SAUDE_MENTAL
    assert orientacao_da_categoria(None) == MENSAGEM_EMERGENCIA
    textos = {c: orientacao_da_categoria(c) for c in ("PSICOSE", "MANIA")}
    assert textos["PSICOSE"] != textos["MANIA"]
    for texto in textos.values():
        assert "192" in texto and "188" in texto
        assert "UPA" in texto and "CAPS" in texto
        assert "NÃO é possível agendar" in texto


def test_mensagem_da_emergencia_usa_orientacao_da_categoria():
    for categoria in ("PSICOSE", "MANIA"):
        msg = mensagem_da_emergencia(categoria, "ligue 123")
        assert msg.startswith(orientacao_da_categoria(categoria))
        assert "ligue 123" in msg


# ---- chat publico: mesma fonte, mesmo bloqueio ---------------------------


async def test_chat_publico_bloqueia_agendamento_em_psicose():
    import json

    redis = com_pipeline(AsyncMock())
    redis.get = AsyncMock(return_value=json.dumps({
        "token": "t", "canal": "PORTAL", "mensagens": [], "estado": "OUVINDO_SINTOMAS",
        "dados_coletados": {"sintomas": [], "especialidade": None, "medico": None,
                            "horario": None, "perguntas_coleta": 0},
    }))
    redis.set = AsyncMock(return_value=True)
    redis.delete = AsyncMock(return_value=1)
    service = ChatService(AsyncMock(), redis)
    r = await service.processar_mensagem("t", "estou ouvindo vozes que mandam eu me esconder")
    assert r["emergencia"] is True
    assert "CAPS" in r["resposta"]
    salvo = json.loads(redis.set.call_args.args[1])
    assert salvo["emergencia_bloqueada"] is True
    assert salvo["emergencia_categoria"] == "PSICOSE"
