"""T165 — deteccao confiavel de emergencia e bloqueio de agendamento na sessao."""

import json
from unittest.mock import AsyncMock, patch
from tests.fabrica import com_pipeline

import pytest

from app.services.ia.chat_service import ChatService
from app.services.ia.triagem import (
    MENSAGEM_EMERGENCIA,
    MENSAGEM_EMERGENCIA_SAUDE_MENTAL,
    classificar_emergencia,
    detectar_emergencia,
)

POSITIVOS = [
    "convulsão",
    "convulsao",
    "Meu filho está tendo uma CONVULSÃO",
    "dor forte no peito",
    "dor muito forte no peito",
    "sinto uma dor   no   peito",
    "aperto no peito",
    "não consigo respirar",
    "nao consigo respirar",
    "estou sem ar",
    "falta de ar",
    "dificuldade para respirar",
    "perda de consciência",
    "perdeu a consciência",
    "desmaiei",
    "ela desmaiou agora",
    "acho que é um AVC",
    "derrame",
    "minha boca ficou torta",
    "fraqueza de um lado do corpo",
    "fala arrastada de repente",
    "sangramento intenso",
    "estou sangrando muito",
    "não para de sangrar",
    "vomitando sangue",
    "hemorragia",
    "quero me matar",
    "estou pensando em suicídio",
    "não quero mais viver",
    "reação alérgica, a garganta está fechando",
    "anafilaxia",
    "queimadura grave no braço",
    "queimadura de terceiro grau",
    "ele tomou veneno",
    "acho que foi uma overdose",
    "intoxicação por remédio",
    "acho que estou tendo um infarto",
    "ela parou de respirar",
    "quero tirar a própria vida",
    "vou acabar com a própria vida",
    "tirar a minha vida",
    "ele quer se matar",
    "ela tentou se matar",
    "tentei me matar",
    "queria morrer",
    "penso em morrer todo dia",
    "vou me jogar da ponte",
    "meu pai está desacordado",
    "mal consigo respirar",
    "ele está respirando com dificuldade",
    "estou com dor de peito",
    "fraqueza do lado esquerdo",
    "fraqueza no lado direito do corpo",
    "não tenho febre mas estou com dor no peito",
    "não tenho falta de ar, mas desmaiei",
    "sem dor de cabeça, quero me matar",
    "não tenho dor no peito mas quero morrer",
    "não sinto nada e desmaiei",
    "ele não tem reação e desmaiou",
    "não tenho febre e desmaiei",
    "sem dor com desmaio",
]

NEGATIVOS = [
    "dor de cabeça",
    "estou com dor de cabeça leve",
    "dor de garganta",
    "dor nas costas",
    "tosse e coriza",
    "quero marcar uma consulta de rotina",
    "tenho febre baixa",
    "preciso renovar a receita",
    "dor no joelho",
    "morri de rir com essa piada",
    "vou morrer de rir",
    "estou morrendo de vergonha",
    "quero morrer de vergonha",
    "não tenho falta de ar",
    "nao sinto dor no peito",
    "sem dor no peito",
    "nunca tive convulsão",
    "não estou com falta de ar nem tontura",
    "não tenho nenhuma dor no peito",
    "não tive desmaio",
    "a sala esta sem ar condicionado",
    "",
]


@pytest.mark.parametrize("texto", POSITIVOS)
def test_detecta_emergencia(texto):
    assert detectar_emergencia(texto) is True


@pytest.mark.parametrize("texto", NEGATIVOS)
def test_nao_detecta_falso_positivo(texto):
    assert detectar_emergencia(texto) is False


def test_ideacao_suicida_menciona_cvv_188():
    assert classificar_emergencia("quero me matar") == "SAUDE_MENTAL"
    assert "188" in MENSAGEM_EMERGENCIA_SAUDE_MENTAL
    assert "192" in MENSAGEM_EMERGENCIA_SAUDE_MENTAL
    assert classificar_emergencia("convulsão") == "CLINICA"


def test_negacao_so_de_sintomas_clinicos_nunca_de_ideacao_suicida():
    assert classificar_emergencia("nao tenho falta de ar") is None
    assert classificar_emergencia("não tenho febre mas estou com dor no peito") == "CLINICA"
    assert classificar_emergencia("não tenho vontade de viver, quero me matar") == "SAUDE_MENTAL"


def test_mensagem_tem_saida_para_falar_com_humano():
    assert "recepção da clínica" in MENSAGEM_EMERGENCIA_E_SAIDA("CLINICA", None)
    assert "(11) 4000-1234" in MENSAGEM_EMERGENCIA_E_SAIDA("CLINICA", "ligue (11) 4000-1234")


def MENSAGEM_EMERGENCIA_E_SAIDA(cat, contato):
    from app.services.ia.triagem import mensagem_da_emergencia

    return mensagem_da_emergencia(cat, contato)


async def test_whatsapp_pendente_ideacao_suicida_recebe_cvv_188():
    from app.services.whatsapp_respostas import tratar_resposta_pendente

    with patch("app.services.whatsapp_respostas.obter_pendencia", AsyncMock(return_value={"tipo": "fila"})):
        r = await tratar_resposta_pendente(AsyncMock(), AsyncMock(), "5511", "quero me matar", 1)
        assert "188" in r and "192" in r
        r = await tratar_resposta_pendente(AsyncMock(), AsyncMock(), "5511", "dor forte no peito", 1)
        assert "192" in r and "188" not in r


async def test_bloqueio_informa_contato_da_unidade(service, mock_redis):
    mock_redis.get.return_value = _sessao("OUVINDO_SINTOMAS", estabelecimento_id=1)
    service.db.get = AsyncMock(return_value=type("U", (), {"telefone": "1140001234"})())
    r = await service.processar_mensagem("t", "dor forte no peito")
    assert "1140001234" in r["resposta"]
    salvo = json.loads(mock_redis.set.call_args.args[1])
    assert "1140001234" in salvo["emergencia_contato"]


# ---- fluxo do chat -------------------------------------------------------


@pytest.fixture
def mock_redis():
    redis = com_pipeline(AsyncMock())
    redis.get = AsyncMock(return_value=None)
    redis.set = AsyncMock(return_value=True)
    redis.delete = AsyncMock(return_value=1)
    return redis


@pytest.fixture
def service(mock_redis):
    return ChatService(AsyncMock(), mock_redis)


def _sessao(estado, **extra) -> str:
    return json.dumps({
        "token": "t", "canal": "PORTAL", "mensagens": [], "estado": estado,
        "dados_coletados": {"sintomas": [], "especialidade": None, "medico": None,
                            "horario": None, "perguntas_coleta": 0},
        **extra,
    })


async def test_emergencia_marca_sessao_e_bloqueia_mensagens_seguintes(service, mock_redis):
    mock_redis.get.return_value = _sessao("OUVINDO_SINTOMAS")
    r = await service.processar_mensagem("t", "dor forte no peito")
    assert r["emergencia"] is True
    salvo = json.loads(mock_redis.set.call_args.args[1])
    assert salvo["emergencia_bloqueada"] is True

    # mensagens seguintes (inclusive de agendamento) repetem o SAMU e nao avancam
    for estado, msg in [
        ("APRESENTANDO_SLOTS", "confirmar:1"),
        ("CONFIRMANDO", "sim"),
        ("COLETANDO_CONTATO", "11999999999"),
        ("OUVINDO_SINTOMAS", "quero marcar uma consulta"),
    ]:
        mock_redis.get.return_value = _sessao(estado, emergencia_bloqueada=True)
        with patch.object(service, "_criar_llm") as llm, \
                patch.object(service, "_processar_criar_agendamento") as criar, \
                patch.object(service, "_processar_slot_selecionado") as slot:
            r = await service.processar_mensagem("t", msg)
        llm.assert_not_called()
        criar.assert_not_called()
        slot.assert_not_called()
        assert r["emergencia"] is True
        assert "192" in r["resposta"]


@pytest.mark.parametrize("metodo", [
    "_processar_criar_agendamento", "_processar_slot_selecionado",
    "_processar_coleta_contato", "_processar_oferta_fila",
])
async def test_caminhos_de_agendamento_recusam_sessao_com_emergencia(service, metodo):
    dados = {"contato_step": "cpf"}
    r = await getattr(service, metodo)(
        "t", {"emergencia_bloqueada": True, "estado": "CONFIRMANDO"}, "sim", dados, [],
    )
    assert r["emergencia"] is True
    assert "192" in r["resposta"]


# ---- emergencia com a sessao ocupada (lock nao adquirido) -----------------


async def test_emergencia_com_lock_ocupado_orienta_e_bloqueia_agendamento_depois(service):
    """I1: sem o lock, a emergencia ainda recebe SAMU e o bloqueio vale para o agendamento seguinte."""
    guardado: dict[str, str] = {}
    sessao = _sessao("CONFIRMANDO")

    async def get(chave):
        return sessao if chave == "chat:session:t" else guardado.get(chave)

    async def set_(chave, valor, **_):
        guardado[chave] = valor
        return True

    service.redis.get = AsyncMock(side_effect=get)
    service.redis.set = AsyncMock(side_effect=set_)

    with patch("app.services.ia.chat_service.limites_chat.LockDaSessao") as lock_cls:
        lock_cls.return_value.adquirir = AsyncMock(return_value=False)
        r = await service.processar_mensagem("t", "estou com muita dor no peito")
    assert r["emergencia"] is True
    assert "192" in r["resposta"]
    assert "Ainda estou processando" not in r["resposta"]

    # depois, com o lock livre, o agendamento e recusado mesmo com a sessao antiga sem a marca
    with patch.object(service, "_criar_llm") as llm:
        r2 = await service.processar_mensagem("t", "sim")
    llm.assert_not_called()
    assert r2["emergencia"] is True
    assert "192" in r2["resposta"]


async def test_emergencia_sem_lock_de_saude_mental_usa_cvv(service):
    service.redis.set = AsyncMock(return_value=True)
    with patch("app.services.ia.chat_service.limites_chat.LockDaSessao") as lock_cls:
        lock_cls.return_value.adquirir = AsyncMock(return_value=False)
        r = await service.processar_mensagem("t", "quero me matar")
    assert r["emergencia"] is True
    assert "188" in r["resposta"]
