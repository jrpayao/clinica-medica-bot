"""T168 — login do paciente por código no WhatsApp, refresh revogável e `sub` opaco."""

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.redis import get_redis
from app.core.security import create_access_token, create_refresh_token, hash_password, verify_token
from app.main import app
from app.models.cliente import Cliente
from app.models.usuario import Usuario, UsuarioRole
from app.services import auth_service, sessao_token
from tests.fabrica import (
    Caixa,
    RedisFalso,
    cabecalho,
    cpf_valido,
    criar_cliente,
    criar_estabelecimento,
)


@pytest.fixture
def redis():
    falso = RedisFalso()
    app.dependency_overrides[get_redis] = lambda: falso
    return falso


@pytest.fixture
def caixa(monkeypatch):
    envios = Caixa()
    monkeypatch.setattr(auth_service.mensageria, "enviar_whatsapp", envios)
    return envios


def _codigo_enviado(caixa: Caixa) -> str:
    texto = caixa.textos[-1]
    return next(p for p in texto.replace(".", " ").split() if p.isdigit() and len(p) == 6)


async def _pedir(client, cpf, est_id):
    return await client.post("/v1/auth/sms/request", json={"cpf": cpf, "estabelecimento_id": est_id})


async def _verificar(client, cpf, est_id, codigo):
    return await client.post(
        "/v1/auth/sms/verify", json={"cpf": cpf, "estabelecimento_id": est_id, "codigo": codigo}
    )


# ── Pedido do código ────────────────────────────────────────────────────────

async def test_codigo_vai_por_whatsapp_para_o_telefone_do_cadastro_e_nunca_na_resposta(
    db_session, async_client, redis, caixa, monkeypatch
):
    monkeypatch.setattr(settings, "debug", True)
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est, telefone="(11) 98888-7777")

    r = await _pedir(async_client, cliente.cpf, est.id)

    assert r.status_code == 200
    codigo = _codigo_enviado(caixa)
    assert caixa.enviadas[-1][0] == "(11) 98888-7777"
    assert codigo not in r.text and "dev_codigo" not in r.text


async def test_codigo_fica_guardado_so_como_hash_com_ttl_de_5_minutos(db_session, async_client, redis, caixa):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)

    await _pedir(async_client, cliente.cpf, est.id)

    codigo = _codigo_enviado(caixa)
    assert all(codigo != v for v in redis.dados.values())
    chaves = [k for k in redis.dados if k.startswith("login:codigo:")]
    assert len(chaves) == 1 and redis.ttl[chaves[0]] == 300
    assert len(redis.dados[chaves[0]]) == 64  # hmac-sha256 em hex


async def test_cpf_desconhecido_tem_a_mesma_resposta_nao_envia_e_nao_cadastra(
    db_session, async_client, redis, caixa
):
    est = await criar_estabelecimento(db_session)
    conhecido = await criar_cliente(db_session, est)
    desconhecido = cpf_valido()

    r_ok = await _pedir(async_client, conhecido.cpf, est.id)
    r_ruim = await _pedir(async_client, desconhecido, est.id)

    assert r_ok.status_code == r_ruim.status_code == 200
    assert r_ok.json() == r_ruim.json()
    assert len(caixa.enviadas) == 1
    assert (await db_session.execute(select(Cliente).where(Cliente.cpf == desconhecido))).first() is None


async def test_paciente_de_outra_unidade_conta_como_desconhecido(db_session, async_client, redis, caixa):
    est_a = await criar_estabelecimento(db_session)
    est_b = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est_a)

    r = await _pedir(async_client, cliente.cpf, est_b.id)

    assert r.status_code == 200 and caixa.enviadas == []


async def test_paciente_inativo_ou_sem_telefone_nao_recebe_codigo_e_a_resposta_e_igual(
    db_session, async_client, redis, caixa
):
    est = await criar_estabelecimento(db_session)
    inativo = await criar_cliente(db_session, est, ativo=False)
    sem_fone = await criar_cliente(db_session, est, telefone=None)

    respostas = [await _pedir(async_client, c.cpf, est.id) for c in (inativo, sem_fone)]

    assert all(r.status_code == 200 for r in respostas)
    assert respostas[0].json() == respostas[1].json()
    assert caixa.enviadas == []


async def test_pedido_exige_a_unidade(async_client, redis):
    r = await async_client.post("/v1/auth/sms/request", json={"cpf": cpf_valido()})
    assert r.status_code == 422


async def test_limite_de_3_pedidos_por_cpf_em_15_minutos(db_session, async_client, redis, caixa):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)

    status = [(await _pedir(async_client, cliente.cpf, est.id)).status_code for _ in range(4)]

    assert status == [200, 200, 200, 429]
    assert len(caixa.enviadas) == 3


async def test_limite_vale_tambem_para_cpf_desconhecido_sem_revelar_existencia(db_session, async_client, redis, caixa):
    est = await criar_estabelecimento(db_session)
    desconhecido = cpf_valido()

    status = [(await _pedir(async_client, desconhecido, est.id)).status_code for _ in range(4)]

    assert status == [200, 200, 200, 429]


async def test_falha_no_envio_nao_vira_erro_para_quem_pediu(db_session, async_client, redis, monkeypatch):
    monkeypatch.setattr(auth_service.mensageria, "enviar_whatsapp", Caixa(sucesso=False))
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)

    assert (await _pedir(async_client, cliente.cpf, est.id)).status_code == 200


async def test_codigo_e_cpf_nao_aparecem_nos_logs(db_session, async_client, redis, caixa, capsys):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)

    await _pedir(async_client, cliente.cpf, est.id)
    codigo = _codigo_enviado(caixa)
    await _verificar(async_client, cliente.cpf, est.id, codigo)

    saida = capsys.readouterr()
    assert codigo not in saida.out + saida.err
    assert cliente.cpf not in saida.out + saida.err


# ── Verificação ─────────────────────────────────────────────────────────────

async def _login_paciente(db_session, async_client, caixa, **campos):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est, **campos)
    await _pedir(async_client, cliente.cpf, est.id)
    r = await _verificar(async_client, cliente.cpf, est.id, _codigo_enviado(caixa))
    assert r.status_code == 200, r.text
    return est, cliente, r.json()


async def test_codigo_correto_devolve_tokens_com_sub_opaco_e_sem_cpf(db_session, async_client, redis, caixa):
    est, cliente, tokens = await _login_paciente(db_session, async_client, caixa)

    for chave in ("access_token", "refresh_token"):
        payload = verify_token(tokens[chave])
        assert payload["sub"] == f"cliente:{cliente.id}"
        assert payload["role"] == "PACIENTE_EXTERNO"
        assert payload["estabelecimento_id"] == est.id
        assert cliente.cpf not in str(payload)


async def test_token_do_paciente_acessa_a_area_dele(db_session, async_client, redis, caixa):
    _, _, tokens = await _login_paciente(db_session, async_client, caixa)

    r = await async_client.get(
        "/v1/paciente/atendimentos", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )

    assert r.status_code == 200


async def test_codigo_so_vale_uma_vez(db_session, async_client, redis, caixa):
    est, cliente, _ = await _login_paciente(db_session, async_client, caixa)

    r = await _verificar(async_client, cliente.cpf, est.id, _codigo_enviado(caixa))

    assert r.status_code == 401


async def test_codigo_errado_5_vezes_invalida_ate_o_codigo_certo(db_session, async_client, redis, caixa):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    await _pedir(async_client, cliente.cpf, est.id)
    certo = _codigo_enviado(caixa)
    errado = "000000" if certo != "000000" else "111111"

    status = [(await _verificar(async_client, cliente.cpf, est.id, errado)).status_code for _ in range(5)]
    depois = await _verificar(async_client, cliente.cpf, est.id, certo)

    assert status == [401] * 5
    assert depois.status_code == 401


async def test_quatro_erros_nao_impedem_o_codigo_certo(db_session, async_client, redis, caixa):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    await _pedir(async_client, cliente.cpf, est.id)
    certo = _codigo_enviado(caixa)
    errado = "000000" if certo != "000000" else "111111"
    for _ in range(4):
        await _verificar(async_client, cliente.cpf, est.id, errado)

    assert (await _verificar(async_client, cliente.cpf, est.id, certo)).status_code == 200


async def test_novo_pedido_zera_as_tentativas(db_session, async_client, redis, caixa):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    await _pedir(async_client, cliente.cpf, est.id)
    errado = "000000" if _codigo_enviado(caixa) != "000000" else "111111"
    for _ in range(5):
        await _verificar(async_client, cliente.cpf, est.id, errado)

    await _pedir(async_client, cliente.cpf, est.id)

    assert (await _verificar(async_client, cliente.cpf, est.id, _codigo_enviado(caixa))).status_code == 200


async def test_verificar_cpf_desconhecido_ou_unidade_errada_tem_a_mesma_mensagem(db_session, async_client, redis, caixa):
    est = await criar_estabelecimento(db_session)
    outra = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    await _pedir(async_client, cliente.cpf, est.id)
    certo = _codigo_enviado(caixa)

    desconhecido = await _verificar(async_client, cpf_valido(), est.id, "123456")
    unidade_errada = await _verificar(async_client, cliente.cpf, outra.id, certo)
    errado = await _verificar(async_client, cliente.cpf, est.id, "999999" if certo != "999999" else "888888")

    assert desconhecido.status_code == unidade_errada.status_code == errado.status_code == 401
    assert desconhecido.json() == unidade_errada.json() == errado.json()


async def test_verificar_nao_cadastra_paciente(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    cpf = cpf_valido()

    r = await _verificar(async_client, cpf, est.id, "123456")

    assert r.status_code == 401
    assert (await db_session.execute(select(Cliente).where(Cliente.cpf == cpf))).first() is None


# ── Identidade e compatibilidade do token ───────────────────────────────────

async def test_token_antigo_com_cpf_no_sub_nao_vale_na_area_do_paciente(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    antigo = create_access_token(
        {"sub": cliente.cpf, "role": "PACIENTE_EXTERNO", "cliente_id": cliente.id, "estabelecimento_id": est.id}
    )

    r = await async_client.get("/v1/paciente/atendimentos", headers={"Authorization": f"Bearer {antigo}"})

    assert r.status_code == 401


async def test_paciente_desativado_perde_o_acesso_na_hora(db_session, async_client, redis, caixa):
    _, cliente, tokens = await _login_paciente(db_session, async_client, caixa)
    cliente.ativo = False
    await db_session.flush()

    r = await async_client.get(
        "/v1/paciente/atendimentos", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )

    assert r.status_code == 401


# ── Refresh revogável ───────────────────────────────────────────────────────

async def _refresh(client, token):
    return await client.post("/v1/auth/refresh", json={"refresh_token": token})


async def test_refresh_do_paciente_ativo_funciona_e_mantem_o_sub(db_session, async_client, redis, caixa):
    _, cliente, tokens = await _login_paciente(db_session, async_client, caixa)

    r = await _refresh(async_client, tokens["refresh_token"])

    assert r.status_code == 200
    assert verify_token(r.json()["access_token"])["sub"] == f"cliente:{cliente.id}"


async def test_refresh_de_paciente_desativado_e_recusado(db_session, async_client, redis, caixa):
    _, cliente, tokens = await _login_paciente(db_session, async_client, caixa)
    cliente.ativo = False
    await db_session.flush()

    assert (await _refresh(async_client, tokens["refresh_token"])).status_code == 401


async def test_refresh_de_paciente_apagado_e_recusado(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    token = create_refresh_token(
        {"sub": "cliente:99999999", "role": "PACIENTE_EXTERNO", "estabelecimento_id": est.id}
    )

    assert (await _refresh(async_client, token)).status_code == 401


async def test_refresh_com_sub_legado_de_cpf_e_recusado(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    token = create_refresh_token(
        {"sub": cliente.cpf, "role": "PACIENTE_EXTERNO", "cliente_id": cliente.id, "estabelecimento_id": est.id}
    )

    assert (await _refresh(async_client, token)).status_code == 401


async def _usuario(db, est, role=UsuarioRole.RECEPCIONISTA, senha="senha123", **campos) -> Usuario:
    usuario = Usuario(
        nome="Rita Recepcao",
        email=f"rita{cpf_valido()}@teste.com",
        senha_hash=hash_password(senha),
        role=role,
        estabelecimento_id=est.id if est else None,
        **campos,
    )
    db.add(usuario)
    await db.flush()
    return usuario


async def _login_equipe(client, usuario, senha="senha123"):
    r = await client.post("/v1/auth/login", json={"email": usuario.email, "senha": senha})
    assert r.status_code == 200, r.text
    return r.json()


async def test_refresh_de_usuario_desativado_e_recusado(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    usuario = await _usuario(db_session, est)
    tokens = await _login_equipe(async_client, usuario)
    usuario.ativo = False
    await db_session.flush()

    assert (await _refresh(async_client, tokens["refresh_token"])).status_code == 401


async def test_refresh_de_usuario_ativo_funciona(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    usuario = await _usuario(db_session, est)
    tokens = await _login_equipe(async_client, usuario)

    r = await _refresh(async_client, tokens["refresh_token"])

    assert r.status_code == 200
    assert verify_token(r.json()["access_token"])["sub"] == str(usuario.id)


async def test_refresh_de_usuario_que_mudou_de_unidade_ou_de_perfil_e_recusado(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    outra = await criar_estabelecimento(db_session)
    usuario = await _usuario(db_session, est)
    tokens = await _login_equipe(async_client, usuario)
    usuario.estabelecimento_id = outra.id
    await db_session.flush()
    assert (await _refresh(async_client, tokens["refresh_token"])).status_code == 401

    usuario.estabelecimento_id = est.id
    usuario.role = UsuarioRole.ADMIN_ESTABELECIMENTO
    await db_session.flush()
    assert (await _refresh(async_client, tokens["refresh_token"])).status_code == 401


async def test_refresh_de_usuario_apagado_e_de_sub_invalido_e_recusado(db_session, async_client, redis):
    apagado = create_refresh_token({"sub": "99999999", "role": "RECEPCIONISTA"})
    invalido = create_refresh_token({"sub": "abc", "role": "RECEPCIONISTA"})

    assert (await _refresh(async_client, apagado)).status_code == 401
    assert (await _refresh(async_client, invalido)).status_code == 401


async def test_admin_global_renova_sem_unidade(db_session, async_client, redis):
    usuario = await _usuario(db_session, None, role=UsuarioRole.ADMIN_GLOBAL)
    tokens = await _login_equipe(async_client, usuario)

    assert (await _refresh(async_client, tokens["refresh_token"])).status_code == 200


# ── Versão de token ─────────────────────────────────────────────────────────

async def test_login_interno_leva_a_versao_vigente_do_usuario(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    usuario = await _usuario(db_session, est)
    await sessao_token.invalidar_tokens(redis, str(usuario.id))

    tokens = await _login_equipe(async_client, usuario)

    assert verify_token(tokens["access_token"])["tv"] == 1
    assert verify_token(tokens["refresh_token"])["tv"] == 1


async def test_invalidar_tokens_derruba_access_e_refresh_antigos(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    usuario = await _usuario(db_session, est, role=UsuarioRole.ADMIN_ESTABELECIMENTO)
    tokens = await _login_equipe(async_client, usuario)
    auth = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert (await async_client.get("/v1/admin/usuarios/", headers=auth)).status_code == 200

    await sessao_token.invalidar_tokens(redis, str(usuario.id))

    assert (await async_client.get("/v1/admin/usuarios/", headers=auth)).status_code == 401
    assert (await _refresh(async_client, tokens["refresh_token"])).status_code == 401


async def test_desativar_usuario_no_admin_revoga_os_tokens_dele(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    alvo = await _usuario(db_session, est)
    gestor = await _usuario(db_session, est, role=UsuarioRole.ADMIN_ESTABELECIMENTO)
    tokens = await _login_equipe(async_client, alvo)
    admin = {"Authorization": f"Bearer {(await _login_equipe(async_client, gestor))['access_token']}"}

    r = await async_client.patch(f"/v1/admin/usuarios/{alvo.id}", json={"ativo": False}, headers=admin)

    assert r.status_code == 200, r.text
    auth = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert (await async_client.get("/v1/paciente/atendimentos", headers=auth)).status_code == 401  # 401 antes do 403
    assert (await _refresh(async_client, tokens["refresh_token"])).status_code == 401


async def test_editar_so_o_nome_nao_revoga_tokens(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)
    alvo = await _usuario(db_session, est)
    gestor = await _usuario(db_session, est, role=UsuarioRole.ADMIN_ESTABELECIMENTO)
    tokens = await _login_equipe(async_client, alvo)
    admin = {"Authorization": f"Bearer {(await _login_equipe(async_client, gestor))['access_token']}"}

    await async_client.patch(f"/v1/admin/usuarios/{alvo.id}", json={"nome": "Novo Nome"}, headers=admin)

    assert (await _refresh(async_client, tokens["refresh_token"])).status_code == 200


async def test_token_sem_versao_vale_enquanto_o_dono_nunca_foi_revogado(db_session, async_client, redis):
    est = await criar_estabelecimento(db_session)

    r = await async_client.get("/v1/admin/usuarios/", headers=cabecalho(est, role="ADMIN_ESTABELECIMENTO"))

    assert r.status_code == 200


async def test_redis_fora_do_ar_nao_derruba_a_checagem_de_acesso(db_session, async_client):
    class RedisQuebrado:
        async def get(self, *_):
            raise ConnectionError("fora")

    app.dependency_overrides[get_redis] = lambda: RedisQuebrado()
    est = await criar_estabelecimento(db_session)

    r = await async_client.get("/v1/admin/usuarios/", headers=cabecalho(est, role="ADMIN_ESTABELECIMENTO"))

    assert r.status_code == 200


async def test_acesso_negado_nao_registra_cpf_nos_logs(db_session, async_client, redis, capsys):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    token = create_access_token(
        {"sub": f"cliente:{cliente.id}", "role": "PACIENTE_EXTERNO", "estabelecimento_id": est.id}
    )

    r = await async_client.get("/v1/admin/usuarios/", headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 403
    saida = capsys.readouterr()
    assert cliente.cpf not in saida.out + saida.err


def test_hash_do_codigo_nao_e_o_proprio_codigo_e_depende_do_dono():
    um = auth_service.hash_codigo("123456", 1, "12345678901")
    assert um != "123456" and len(um) == 64
    assert um != auth_service.hash_codigo("123456", 2, "12345678901")
    assert um == auth_service.hash_codigo("123456", 1, "12345678901")


# ── Fix round 1: tempo de resposta e robustez ───────────────────────────────

async def test_pedido_nao_aguarda_o_envio_pelo_provedor(db_session, redis, monkeypatch):
    """O envio roda como tarefa de fundo: o serviço devolve sem chamar o provedor."""
    from fastapi import BackgroundTasks

    envios = Caixa()
    monkeypatch.setattr(auth_service.mensageria, "enviar_whatsapp", envios)
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    fundo = BackgroundTasks()

    await auth_service.AuthService(db_session, redis).solicitar_codigo_sms(cliente.cpf, est.id, fundo)

    assert envios.enviadas == [] and len(fundo.tasks) == 1
    await fundo()
    assert len(envios.enviadas) == 1


async def test_cpf_desconhecido_faz_o_mesmo_trabalho_no_redis_e_nao_agenda_envio(db_session, redis, monkeypatch):
    from fastapi import BackgroundTasks

    monkeypatch.setattr(auth_service.mensageria, "enviar_whatsapp", Caixa())
    est = await criar_estabelecimento(db_session)
    fundo = BackgroundTasks()

    await auth_service.AuthService(db_session, redis).solicitar_codigo_sms(cpf_valido(), est.id, fundo)

    assert fundo.tasks == []
    assert any(k.startswith("login:isca:") for k in redis.dados)
    assert not any(k.startswith("login:codigo:") for k in redis.dados)


async def test_falha_do_provedor_na_tarefa_de_fundo_nao_propaga(monkeypatch):
    async def quebra(*_):
        raise RuntimeError("provedor fora")

    monkeypatch.setattr(auth_service.mensageria, "enviar_whatsapp", quebra)

    await auth_service._enviar_codigo("11988887777", "oi")


async def test_desativar_usuario_com_redis_fora_do_ar_nao_da_500():
    class Quebrado:
        async def incr(self, *_):
            raise ConnectionError("fora")

    await sessao_token.invalidar_tokens(Quebrado(), "1")


async def test_contador_de_janela_define_ttl_na_mesma_transacao(redis):
    from app.services.ia.limites_chat import contar_na_janela

    assert [await contar_na_janela(redis, "k", 60) for _ in range(3)] == [1, 2, 3]
    assert redis.ttl["k"] == 60


async def test_codigo_certo_so_e_consumido_uma_vez(db_session, redis, caixa):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    servico = auth_service.AuthService(db_session, redis)
    await servico.solicitar_codigo_sms(cliente.cpf, est.id)
    codigo = _codigo_enviado(caixa)

    await servico.verificar_codigo_sms(cliente.cpf, est.id, codigo)

    with pytest.raises(auth_service.CodigoInvalidoError):
        await servico.verificar_codigo_sms(cliente.cpf, est.id, codigo)
