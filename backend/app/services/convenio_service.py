import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cliente import Cliente
from app.models.cliente_convenio import ClienteConvenio
from app.models.convenio import Convenio
from app.models.convenio_plano import ConvenioPlano
from app.schemas.cliente_convenio import ClienteConvenioCreate, ClienteConvenioUpdate
from app.schemas.convenio import ConvenioCreate, ConvenioUpdate
from app.schemas.convenio_plano import ConvenioPlanoCreate, ConvenioPlanoUpdate

log = structlog.get_logger(__name__)


class ConvenioService:
    """Todo acesso por id exige a unidade: o que é de outra unidade se comporta como inexistente (None)."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Operadoras ──────────────────────────────────────────────

    async def listar_ativos(self, estabelecimento_id: int) -> list[Convenio]:
        result = await self.db.execute(
            select(Convenio)
            .where(Convenio.estabelecimento_id == estabelecimento_id, Convenio.ativo == True)  # noqa: E712
            .order_by(Convenio.nome)
        )
        return result.scalars().all()

    async def listar_todos(self, estabelecimento_id: int) -> list[Convenio]:
        result = await self.db.execute(
            select(Convenio)
            .where(Convenio.estabelecimento_id == estabelecimento_id)
            .order_by(Convenio.nome)
        )
        return result.scalars().all()

    async def criar(self, dados: ConvenioCreate, estabelecimento_id: int) -> Convenio:
        convenio = Convenio(**dados.model_dump(), estabelecimento_id=estabelecimento_id)
        self.db.add(convenio)
        await self.db.commit()
        await self.db.refresh(convenio)
        return convenio

    async def _convenio_da_unidade(self, convenio_id: int, estabelecimento_id: int) -> Convenio | None:
        return (
            await self.db.execute(
                select(Convenio).where(
                    Convenio.id == convenio_id, Convenio.estabelecimento_id == estabelecimento_id
                )
            )
        ).scalar_one_or_none()

    async def atualizar(
        self, convenio_id: int, dados: ConvenioUpdate, estabelecimento_id: int
    ) -> Convenio | None:
        convenio = await self._convenio_da_unidade(convenio_id, estabelecimento_id)
        if not convenio:
            return None
        for campo, valor in dados.model_dump(exclude_unset=True).items():
            setattr(convenio, campo, valor)
        await self.db.commit()
        await self.db.refresh(convenio)
        return convenio

    # ── Planos ───────────────────────────────────────────────────

    async def listar_planos(self, convenio_id: int, estabelecimento_id: int) -> list[ConvenioPlano] | None:
        """None quando o convênio não é da unidade."""
        if not await self._convenio_da_unidade(convenio_id, estabelecimento_id):
            return None
        result = await self.db.execute(
            select(ConvenioPlano)
            .where(ConvenioPlano.convenio_id == convenio_id)
            .order_by(ConvenioPlano.nome)
        )
        return result.scalars().all()

    async def criar_plano(
        self, convenio_id: int, dados: ConvenioPlanoCreate, estabelecimento_id: int
    ) -> ConvenioPlano | None:
        if not await self._convenio_da_unidade(convenio_id, estabelecimento_id):
            return None
        plano = ConvenioPlano(**dados.model_dump(), convenio_id=convenio_id)
        self.db.add(plano)
        await self.db.commit()
        await self.db.refresh(plano)
        return plano

    async def atualizar_plano(
        self, convenio_id: int, plano_id: int, dados: ConvenioPlanoUpdate, estabelecimento_id: int
    ) -> ConvenioPlano | None:
        if not await self._convenio_da_unidade(convenio_id, estabelecimento_id):
            return None
        plano = (
            await self.db.execute(
                select(ConvenioPlano).where(
                    ConvenioPlano.id == plano_id, ConvenioPlano.convenio_id == convenio_id
                )
            )
        ).scalar_one_or_none()
        if not plano:
            return None
        for campo, valor in dados.model_dump(exclude_unset=True).items():
            setattr(plano, campo, valor)
        await self.db.commit()
        await self.db.refresh(plano)
        return plano

    # ── Carteirinhas do Cliente ──────────────────────────────────

    async def _cliente_da_unidade(self, cliente_id: int, estabelecimento_id: int) -> bool:
        achado = (
            await self.db.execute(
                select(Cliente.id).where(
                    Cliente.id == cliente_id, Cliente.estabelecimento_id == estabelecimento_id
                )
            )
        ).scalar_one_or_none()
        return achado is not None

    async def _plano_do_convenio(self, plano_id: int, convenio_id: int) -> bool:
        achado = (
            await self.db.execute(
                select(ConvenioPlano.id).where(
                    ConvenioPlano.id == plano_id, ConvenioPlano.convenio_id == convenio_id
                )
            )
        ).scalar_one_or_none()
        return achado is not None

    async def listar_carteirinhas(
        self, cliente_id: int, estabelecimento_id: int
    ) -> list[ClienteConvenio] | None:
        """None quando o cliente não é da unidade."""
        if not await self._cliente_da_unidade(cliente_id, estabelecimento_id):
            return None
        result = await self.db.execute(
            select(ClienteConvenio)
            .where(ClienteConvenio.cliente_id == cliente_id, ClienteConvenio.ativo == True)  # noqa: E712
            .order_by(ClienteConvenio.principal.desc(), ClienteConvenio.created_at)
        )
        return result.scalars().all()

    async def adicionar_carteirinha(
        self, cliente_id: int, dados: ClienteConvenioCreate, estabelecimento_id: int
    ) -> ClienteConvenio | None:
        """None quando cliente, convênio ou plano não pertencem à unidade."""
        if not await self._cliente_da_unidade(cliente_id, estabelecimento_id):
            return None
        if not await self._convenio_da_unidade(dados.convenio_id, estabelecimento_id):
            return None
        if dados.plano_id is not None and not await self._plano_do_convenio(dados.plano_id, dados.convenio_id):
            return None
        carteirinha = ClienteConvenio(**dados.model_dump(), cliente_id=cliente_id)
        self.db.add(carteirinha)
        await self.db.commit()
        await self.db.refresh(carteirinha)
        log.info("carteirinha_adicionada", cliente_id=cliente_id, convenio_id=dados.convenio_id)
        return carteirinha

    async def atualizar_carteirinha(
        self, cliente_id: int, cc_id: int, dados: ClienteConvenioUpdate, estabelecimento_id: int
    ) -> ClienteConvenio | None:
        if not await self._cliente_da_unidade(cliente_id, estabelecimento_id):
            return None
        cc = (
            await self.db.execute(
                select(ClienteConvenio).where(
                    ClienteConvenio.id == cc_id, ClienteConvenio.cliente_id == cliente_id
                )
            )
        ).scalar_one_or_none()
        if not cc:
            return None
        alteracoes = dados.model_dump(exclude_unset=True)
        plano_id = alteracoes.get("plano_id")
        if plano_id is not None and not await self._plano_do_convenio(plano_id, cc.convenio_id):
            return None
        for campo, valor in alteracoes.items():
            setattr(cc, campo, valor)
        await self.db.commit()
        await self.db.refresh(cc)
        return cc
