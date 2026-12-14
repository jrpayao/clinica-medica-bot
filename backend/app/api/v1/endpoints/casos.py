"""Modalidades por unidade e casos (G32): configuração da equipe e área do paciente."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies import get_cliente_atual, require_estabelecimento, require_role, require_staff
from app.core.database import get_db
from app.core.ip import ip_do_cliente
from app.models.caso import Caso, ModalidadeCaso, StatusCaso
from app.models.cliente import Cliente
from app.schemas.caso import (
    CasoCriarIn,
    CasoEquipeOut,
    CasoOut,
    EscalaDefinicaoOut,
    EscalaEquipeOut,
    EscalaRespostasIn,
    EscalaResultadoOut,
    ModalidadeConfigIn,
    ModalidadeConfigOut,
    ModalidadePacienteOut,
    TriagemIn,
    TriagemOut,
)
from app.services import caso_service, escalas
from app.services.caso_service import CasoErro

# Configuração da modalidade (equipe)
modalidades = APIRouter(prefix="/modalidades", tags=["Modalidades"])
# Staff lê um caso
casos = APIRouter(prefix="/casos", tags=["Casos"])
# Área do paciente
paciente = APIRouter(prefix="/paciente", tags=["Paciente — Casos"])

STATUS_CANCELAVEIS_PELO_PACIENTE = (StatusCaso.TRIAGEM, StatusCaso.AGUARDANDO_PAGAMENTO)


def _erro_409(exc: CasoErro) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.mensagem)


@modalidades.get("", response_model=list[ModalidadeConfigOut], summary="Modalidades da unidade")
async def listar_modalidades(
    estabelecimento_id: Annotated[int, Depends(require_estabelecimento)],
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[dict, Depends(require_staff)],
):
    config = await caso_service.obter_config(db, estabelecimento_id)
    return list(config.values())


@modalidades.put("/{modalidade}", response_model=ModalidadeConfigOut, summary="Configura uma modalidade")
async def salvar_modalidade(
    modalidade: ModalidadeCaso,
    dados: ModalidadeConfigIn,
    estabelecimento_id: Annotated[int, Depends(require_estabelecimento)],
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[dict, Depends(require_role("ADMIN_GLOBAL", "ADMIN_ESTABELECIMENTO"))],
):
    return await caso_service.salvar_config(
        db, estabelecimento_id, modalidade, dados.ativa, dados.preco_centavos, dados.prazo_horas, dados.termo_versao
    )


@casos.get("/{caso_id}", response_model=CasoEquipeOut, summary="Detalhe do caso (equipe)")
async def ler_caso(
    caso_id: int,
    estabelecimento_id: Annotated[int, Depends(require_estabelecimento)],
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[dict, Depends(require_staff)],
):
    linha = (
        await db.execute(
            select(Caso, Cliente.nome)
            .join(Cliente, Cliente.id == Caso.cliente_id)
            .where(Caso.id == caso_id, Caso.estabelecimento_id == estabelecimento_id)
        )
    ).first()
    if linha is None:
        raise HTTPException(status_code=404, detail="Caso não encontrado")
    caso, cliente_nome = linha
    campos = {nome: getattr(caso, nome) for nome in CasoEquipeOut.model_fields if nome != "cliente_nome"}
    return CasoEquipeOut(**campos, cliente_nome=cliente_nome)


@casos.get("/{caso_id}/escalas", response_model=list[EscalaEquipeOut], summary="Escalas respondidas (equipe)")
async def listar_escalas_do_caso(
    caso_id: int,
    estabelecimento_id: Annotated[int, Depends(require_estabelecimento)],
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[dict, Depends(require_role("MEDICO", "ADMIN_ESTABELECIMENTO", "ADMIN_GLOBAL"))],
):
    caso = (
        await db.execute(select(Caso).where(Caso.id == caso_id, Caso.estabelecimento_id == estabelecimento_id))
    ).scalar_one_or_none()
    if caso is None:
        raise HTTPException(status_code=404, detail="Caso não encontrado")
    return await caso_service.listar_escalas(db, caso.id)


async def _caso_do_paciente(db: AsyncSession, cliente: Cliente, caso_id: int) -> Caso:
    caso = (
        await db.execute(
            select(Caso).where(
                Caso.id == caso_id,
                Caso.cliente_id == cliente.id,
                Caso.estabelecimento_id == cliente.estabelecimento_id,
            )
        )
    ).scalar_one_or_none()
    if caso is None:
        raise HTTPException(status_code=404, detail="Caso não encontrado")
    return caso


@paciente.get("/modalidades", response_model=list[ModalidadePacienteOut], summary="Modalidades disponíveis")
async def modalidades_do_paciente(
    cliente: Annotated[Cliente, Depends(get_cliente_atual)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    config = await caso_service.obter_config(db, cliente.estabelecimento_id)
    return [c for c in config.values() if c.ativa]


@paciente.get("/escalas", response_model=list[EscalaDefinicaoOut], summary="Escalas disponíveis")
async def definicoes_das_escalas(_: Annotated[Cliente, Depends(get_cliente_atual)]):
    return escalas.definicoes()


@paciente.post("/casos", response_model=CasoOut, status_code=status.HTTP_201_CREATED, summary="Abre um caso")
async def criar_caso(
    dados: CasoCriarIn,
    response: Response,
    cliente: Annotated[Cliente, Depends(get_cliente_atual)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    try:
        caso, criado = await caso_service.abrir_caso(db, cliente, dados.modalidade)
    except CasoErro as exc:
        raise _erro_409(exc) from exc
    if not criado:
        response.status_code = status.HTTP_200_OK  # já existia um caso aberto
    return caso


@paciente.get("/casos", response_model=list[CasoOut], summary="Meus casos")
async def listar_casos_do_paciente(
    cliente: Annotated[Cliente, Depends(get_cliente_atual)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    consulta = (
        select(Caso)
        .where(Caso.cliente_id == cliente.id, Caso.estabelecimento_id == cliente.estabelecimento_id)
        .order_by(Caso.created_at.desc(), Caso.id.desc())
    )
    return list((await db.execute(consulta)).scalars())


@paciente.get("/casos/{caso_id}", response_model=CasoOut, summary="Detalhe do meu caso")
async def ler_caso_do_paciente(
    caso_id: int,
    cliente: Annotated[Cliente, Depends(get_cliente_atual)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await _caso_do_paciente(db, cliente, caso_id)


@paciente.post("/casos/{caso_id}/cancelar", response_model=CasoOut, summary="Cancela o caso")
async def cancelar_caso(
    caso_id: int,
    cliente: Annotated[Cliente, Depends(get_cliente_atual)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    caso = await _caso_do_paciente(db, cliente, caso_id)
    if caso.status not in STATUS_CANCELAVEIS_PELO_PACIENTE:
        raise HTTPException(status_code=409, detail="Este caso não pode mais ser cancelado")
    try:
        return await caso_service.transicionar(db, caso, StatusCaso.CANCELADO)
    except CasoErro as exc:
        raise _erro_409(exc) from exc


@paciente.post("/casos/{caso_id}/consentimento", response_model=CasoOut, summary="Aceita o termo de consentimento")
async def consentir(
    caso_id: int,
    request: Request,
    cliente: Annotated[Cliente, Depends(get_cliente_atual)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    caso = await _caso_do_paciente(db, cliente, caso_id)
    try:
        return await caso_service.registrar_consentimento(db, caso, ip_do_cliente(request))
    except CasoErro as exc:
        raise _erro_409(exc) from exc


@paciente.post("/casos/{caso_id}/triagem", response_model=TriagemOut, summary="Triagem de risco antes do pagamento")
async def triar(
    caso_id: int,
    dados: TriagemIn,
    cliente: Annotated[Cliente, Depends(get_cliente_atual)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    caso = await _caso_do_paciente(db, cliente, caso_id)
    try:
        resultado = await caso_service.triar_caso(db, caso, dados.queixa, dados.sinais.model_dump())
    except CasoErro as exc:
        raise _erro_409(exc) from exc
    return TriagemOut(
        bloqueado=resultado.bloqueado,
        categoria=resultado.categoria,
        orientacao=resultado.orientacao,
        caso=CasoOut.model_validate(resultado.caso),
    )


@paciente.post(
    "/casos/{caso_id}/escalas/{codigo}", response_model=EscalaResultadoOut, summary="Responde uma escala validada"
)
async def responder_escala(
    caso_id: int,
    codigo: str,
    dados: EscalaRespostasIn,
    cliente: Annotated[Cliente, Depends(get_cliente_atual)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    codigo = codigo.upper()
    caso = await _caso_do_paciente(db, cliente, caso_id)
    if not escalas.codigo_valido(codigo):
        raise HTTPException(status_code=404, detail="Escala não encontrada")
    try:
        feito = await caso_service.registrar_escala(db, caso, codigo, dados.respostas)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except CasoErro as exc:
        raise _erro_409(exc) from exc
    r = feito.resultado
    return EscalaResultadoOut(
        escala=r.codigo,
        pontuacao=r.pontuacao,
        faixa=r.faixa,
        risco=r.risco,
        itens_marcados=r.itens_marcados,
        nota=r.nota,
        orientacao=feito.orientacao,
    )
