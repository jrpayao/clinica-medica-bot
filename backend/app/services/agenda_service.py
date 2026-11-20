from datetime import date, datetime, timedelta

import structlog
from sqlalchemy import or_, outerjoin, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tempo import agora_local, fuso_do_estabelecimento
from app.models.atendimento import Atendimento, AtendimentoStatus
from app.models.especialidade import Especialidade
from app.models.profissional import Profissional
from app.models.cliente import Cliente
from app.models.cliente_convenio import ClienteConvenio
from app.models.profissional_estabelecimento import ProfissionalEstabelecimento
from app.models.slot import Slot, SlotStatus
from app.models.teleconsulta import Modalidade
from app.schemas.atendimento import AtendimentoCreate
from app.services.slot_reserva import tomar_slot

log = structlog.get_logger(__name__)


class AgendaService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def buscar_disponibilidade(
        self,
        estabelecimento_id: int,
        especialidade_id: int | None = None,
        profissional_id: int | None = None,
        data_inicio: date | None = None,
        data_fim: date | None = None,
        convenio_id: int | None = None,
        agora: datetime | None = None,
    ) -> list[Slot]:
        """Busca slots disponíveis do estabelecimento com filtros opcionais.

        Horários de hoje que já passaram não são oferecidos (`agora` é injetável para teste).
        """
        from app.models.profissional import Profissional

        if agora is None:
            agora = agora_local(await fuso_do_estabelecimento(self.db, estabelecimento_id))
        if data_inicio is None:
            data_inicio = agora.date()
        if data_fim is None:
            data_fim = data_inicio + timedelta(days=30)

        query = select(Slot).where(
            Slot.estabelecimento_id == estabelecimento_id,
            Slot.status == SlotStatus.DISPONIVEL,
            Slot.data >= data_inicio,
            Slot.data <= data_fim,
        )

        if data_inicio <= agora.date():
            query = query.where(
                or_(Slot.data > agora.date(), Slot.hora_inicio > agora.time().replace(microsecond=0))
            )

        if profissional_id:
            query = query.where(Slot.profissional_id == profissional_id)

        if especialidade_id:
            query = query.join(Profissional, Slot.profissional_id == Profissional.id).where(
                Profissional.especialidade_id == especialidade_id,
                Profissional.ativo == True,  # noqa: E712
            )

        if convenio_id is not None:
            # Convênios são por estabelecimento — todos os profissionais do estabelecimento
            # atendem os convênios cadastrados para ele. Validar que o convenio_id
            # pertence ao estabelecimento via subquery.
            from app.models.convenio import Convenio as ConvenioModel
            from sqlalchemy import exists

            query = query.where(
                exists().where(
                    ConvenioModel.id == convenio_id,
                    ConvenioModel.estabelecimento_id == estabelecimento_id,
                    ConvenioModel.ativo == True,  # noqa: E712
                )
            )

        query = query.order_by(Slot.data, Slot.hora_inicio)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def agendar_consulta(
        self,
        dados: AtendimentoCreate,
        estabelecimento_id: int,
    ) -> Atendimento:
        """Cria agendamento reservando o slot (respeita a quota mensal de consultas do plano)."""
        result = await self.db.execute(
            select(Slot).where(
                Slot.id == dados.slot_id,
                Slot.estabelecimento_id == estabelecimento_id,
            )
        )
        slot = result.scalar_one_or_none()

        if not slot:
            raise SlotNaoEncontradoError("Slot nao encontrado")

        await self._garantir_referencias_da_unidade(dados, slot, estabelecimento_id)

        if slot.status != SlotStatus.DISPONIVEL:
            raise SlotIndisponivelError("Esse horário acabou de ser ocupado")

        await self._garantir_quota_de_consultas(estabelecimento_id)

        online = dados.modalidade == Modalidade.ONLINE
        if online and not slot.aceita_online:
            raise SlotIndisponivelError("Este horario nao aceita atendimento online")

        ocupado = SlotIndisponivelError("Esse horário acabou de ser ocupado")
        data = dados.model_dump()
        data["estabelecimento_id"] = estabelecimento_id
        atendimento = Atendimento(**data)
        try:
            # Savepoint: se o índice único barrar, só este pedaço é desfeito e a sessão segue utilizável
            async with self.db.begin_nested():
                # UPDATE condicional: só um dos pedidos simultâneos fica com o horário
                if not await tomar_slot(
                    self.db, slot.id, estabelecimento_id=estabelecimento_id
                ):
                    raise ocupado
                self.db.add(atendimento)
                await self.db.flush()
        except IntegrityError as erro:
            # Cinto e suspensório: índice único parcial em atendimentos(slot_id) para atendimentos ativos
            if "uq_atendimentos_slot_ativo" not in str(erro.orig):
                raise
            raise ocupado from None
        await self.db.refresh(atendimento)
        if online:
            from app.services.telemedicina_service import criar_teleconsulta

            await criar_teleconsulta(self.db, atendimento)

        log.info(
            "atendimento_agendado",
            atendimento_id=atendimento.id,
            slot_id=dados.slot_id,
            cliente_id=dados.cliente_id,
            estabelecimento_id=estabelecimento_id,
        )
        return atendimento

    async def _garantir_quota_de_consultas(self, estabelecimento_id: int) -> None:
        """Aplica a quota mensal do plano em todos os canais (portal, chat, WhatsApp e recepção).

        Levanta QuotaConsultasExcedidaError. Unidade sem licença não é barrada aqui: a validade da
        licença é exigida nas rotas e a quota só existe para quem tem plano.
        """
        from app.models.licenca import Licenca
        from app.services.licenca_service import LicencaService

        plano = (
            await self.db.execute(select(Licenca.plano).where(Licenca.estabelecimento_id == estabelecimento_id))
        ).scalar_one_or_none()
        if plano is not None:
            await LicencaService(self.db).verificar_quota_consultas_mes(estabelecimento_id, plano)

    async def _garantir_referencias_da_unidade(
        self, dados: AtendimentoCreate, slot: Slot, estabelecimento_id: int
    ) -> None:
        """Cliente, profissional, especialidade e carteirinha do pedido têm de ser da unidade (404 se não)."""
        if slot.profissional_id != dados.profissional_id:
            raise SlotNaoEncontradoError("Slot nao encontrado")
        for modelo, registro_id, nome in (
            (Cliente, dados.cliente_id, "Cliente"),
            (Especialidade, dados.especialidade_id, "Especialidade"),
        ):
            achado = (
                await self.db.execute(
                    select(modelo.id).where(
                        modelo.id == registro_id, modelo.estabelecimento_id == estabelecimento_id
                    )
                )
            ).scalar_one_or_none()
            if achado is None:
                raise SlotNaoEncontradoError(f"{nome} nao encontrado")
        atende = (
            await self.db.execute(
                select(ProfissionalEstabelecimento.id).where(
                    ProfissionalEstabelecimento.profissional_id == dados.profissional_id,
                    ProfissionalEstabelecimento.estabelecimento_id == estabelecimento_id,
                    ProfissionalEstabelecimento.ativo == True,  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if atende is None:
            raise SlotNaoEncontradoError("Profissional nao encontrado")
        if dados.cliente_convenio_id is not None:
            carteirinha = (
                await self.db.execute(
                    select(ClienteConvenio.id).where(
                        ClienteConvenio.id == dados.cliente_convenio_id,
                        ClienteConvenio.cliente_id == dados.cliente_id,
                    )
                )
            ).scalar_one_or_none()
            if carteirinha is None:
                raise SlotNaoEncontradoError("Carteirinha nao encontrada")

    async def cancelar_consulta(
        self,
        atendimento_id: int,
        motivo: str,
        estabelecimento_id: int | None = None,
    ) -> Atendimento:
        """Cancela atendimento e libera o slot."""
        query = select(Atendimento).where(Atendimento.id == atendimento_id)
        if estabelecimento_id is not None:
            query = query.where(Atendimento.estabelecimento_id == estabelecimento_id)

        result = await self.db.execute(query)
        atendimento = result.scalar_one_or_none()

        if not atendimento:
            raise ConsultaNaoEncontradaError("Atendimento nao encontrado")

        if atendimento.status == AtendimentoStatus.CANCELADA:
            raise ConsultaJaCanceladaError("Atendimento ja esta cancelado")

        if atendimento.status == AtendimentoStatus.REALIZADA:
            raise ConsultaJaRealizadaError("Nao e possivel cancelar atendimento ja realizado")

        atendimento.status = AtendimentoStatus.CANCELADA
        atendimento.observacoes = f"Cancelada: {motivo}"

        slot_result = await self.db.execute(
            select(Slot).where(Slot.id == atendimento.slot_id)
        )
        slot = slot_result.scalar_one_or_none()
        if slot:
            slot.status = SlotStatus.DISPONIVEL

        await self.db.flush()
        await self.db.refresh(atendimento)

        log.info("atendimento_cancelado", atendimento_id=atendimento_id, motivo=motivo)
        return atendimento

    async def buscar_consulta_por_id(
        self,
        atendimento_id: int,
        estabelecimento_id: int | None = None,
    ) -> Atendimento | None:
        """Busca atendimento por ID."""
        query = select(Atendimento).where(Atendimento.id == atendimento_id)
        if estabelecimento_id is not None:
            query = query.where(Atendimento.estabelecimento_id == estabelecimento_id)
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def listar_consultas_paciente(
        self,
        cliente_id: int,
        estabelecimento_id: int | None = None,
    ) -> list[Atendimento]:
        """Lista atendimentos de um cliente."""
        query = select(Atendimento).where(Atendimento.cliente_id == cliente_id)
        if estabelecimento_id is not None:
            query = query.where(Atendimento.estabelecimento_id == estabelecimento_id)
        result = await self.db.execute(
            query.order_by(Atendimento.created_at.desc())
        )
        return list(result.scalars().all())


def _mascarar_cpf(cpf: str | None) -> str:
    """Retorna CPF mascarado: 123.***.***-01"""
    if not cpf or len(cpf) < 11:
        return "***"
    return f"{cpf[:3]}.***.***-{cpf[-2:]}"


async def listar_slots_dia(
    db: AsyncSession,
    data: date,
    estabelecimento_id: int,
    profissional_id: int | None = None,
) -> list[dict]:
    """Lista todos os slots de um dia com atendimento embutido (LEFT JOIN).

    Retorna slots DISPONÍVEIS, AGENDADOS, BLOQUEADOS, ENCAIXES e RESERVADOS.
    Atendimento é None para slots livres.
    CPF do cliente é sempre mascarado.
    """
    q = (
        select(
            Slot.id,
            Slot.profissional_id,
            Profissional.nome,
            Especialidade.nome,
            Slot.data,
            Slot.hora_inicio,
            Slot.hora_fim,
            Slot.status,
            # Atendimento (nullable — LEFT JOIN)
            Atendimento.id,
            Cliente.nome,
            Cliente.cpf,
            Atendimento.urgencia,
            Atendimento.status,
            Atendimento.canal_origem,
            Atendimento.triagem_resumo,
            Atendimento.observacoes,
            Atendimento.created_at,
            Slot.aceita_online,
            Atendimento.modalidade,
        )
        .select_from(
            outerjoin(Slot, Profissional,   Slot.profissional_id       == Profissional.id)
            .outerjoin(Especialidade,       Profissional.especialidade_id == Especialidade.id)
            .outerjoin(Atendimento,         Atendimento.slot_id        == Slot.id)
            .outerjoin(Cliente,             Atendimento.cliente_id     == Cliente.id)
        )
        .where(
            Slot.data == data,
            Slot.estabelecimento_id == estabelecimento_id,
        )
        .order_by(Slot.hora_inicio, Profissional.nome)
    )
    if profissional_id is not None:
        q = q.where(Slot.profissional_id == profissional_id)

    result = await db.execute(q)
    rows = result.all()

    slots: list[dict] = []
    for row in rows:
        (
            slot_id, prof_id, prof_nome, esp_nome,
            slot_data, hora_ini, hora_fim, slot_status,
            atendimento_id, cli_nome, cpf,
            urgencia, atend_status, canal, triagem, obs, created_at, *resto,
        ) = row
        aceita_online = bool(resto[0]) if resto else False
        modalidade = resto[1] if len(resto) > 1 else None

        atendimento = None
        if atendimento_id is not None:
            atendimento = {
                "id":                    atendimento_id,
                "cliente_nome":          cli_nome or "",
                "cliente_cpf_mascarado": _mascarar_cpf(cpf),
                "urgencia":              urgencia.value if hasattr(urgencia, "value") else urgencia,
                "status":                atend_status.value if hasattr(atend_status, "value") else atend_status,
                "canal_origem":          canal.value if hasattr(canal, "value") else canal,
                "triagem_resumo":        triagem,
                "observacoes":           obs,
                "created_at":            created_at.isoformat() if created_at else None,
                "modalidade":            (
                    modalidade.value if hasattr(modalidade, "value") else (modalidade or "PRESENCIAL")
                ),
            }

        slots.append({
            "id":                  slot_id,
            "profissional_id":     prof_id,
            "profissional_nome":   prof_nome or "",
            "especialidade_nome":  esp_nome or "",
            "data":                str(slot_data),
            "hora_inicio":         hora_ini.strftime("%H:%M") if hora_ini else "",
            "hora_fim":            hora_fim.strftime("%H:%M") if hora_fim else "",
            "status":              slot_status.value if hasattr(slot_status, "value") else slot_status,
            "aceita_online":       aceita_online,
            "atendimento":         atendimento,
        })

    return slots


# Exceções de domínio
class SlotNaoEncontradoError(Exception):
    pass


class SlotIndisponivelError(Exception):
    pass


class ConsultaNaoEncontradaError(Exception):
    pass


class ConsultaJaCanceladaError(Exception):
    pass


class ConsultaJaRealizadaError(Exception):
    pass
