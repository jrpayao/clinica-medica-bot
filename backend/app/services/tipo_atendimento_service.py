import structlog
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.estabelecimento import EstabelecimentoSaude
from app.models.profissional_estabelecimento import ProfissionalEstabelecimento
from app.models.tipo_atendimento import TipoAtendimento, profissional_tipo_atendimentos
from app.schemas.tipo_atendimento import TipoAtendimentoCreate, TipoAtendimentoUpdate
from app.schemas.vocabulario import VocabularioUpdate

log = structlog.get_logger(__name__)


class TipoAtendimentoService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Catálogo de serviços ─────────────────────────────────────

    async def listar_ativos(self, estabelecimento_id: int) -> list[TipoAtendimento]:
        result = await self.db.execute(
            select(TipoAtendimento)
            .where(
                TipoAtendimento.estabelecimento_id == estabelecimento_id,
                TipoAtendimento.ativo == True,  # noqa: E712
            )
            .order_by(TipoAtendimento.nome)
        )
        return result.scalars().all()

    async def listar_todos(self, estabelecimento_id: int) -> list[TipoAtendimento]:
        result = await self.db.execute(
            select(TipoAtendimento)
            .where(TipoAtendimento.estabelecimento_id == estabelecimento_id)
            .order_by(TipoAtendimento.nome)
        )
        return result.scalars().all()

    async def criar(self, dados: TipoAtendimentoCreate, estabelecimento_id: int) -> TipoAtendimento:
        tipo = TipoAtendimento(**dados.model_dump(), estabelecimento_id=estabelecimento_id)
        self.db.add(tipo)
        await self.db.commit()
        await self.db.refresh(tipo)
        log.info("tipo_atendimento_criado", nome=tipo.nome, estabelecimento_id=estabelecimento_id)
        return tipo

    async def _tipo_da_unidade(self, tipo_id: int, estabelecimento_id: int) -> TipoAtendimento | None:
        return (
            await self.db.execute(
                select(TipoAtendimento).where(
                    TipoAtendimento.id == tipo_id, TipoAtendimento.estabelecimento_id == estabelecimento_id
                )
            )
        ).scalar_one_or_none()

    async def _profissional_da_unidade(self, profissional_id: int, estabelecimento_id: int) -> bool:
        achado = (
            await self.db.execute(
                select(ProfissionalEstabelecimento.id).where(
                    ProfissionalEstabelecimento.profissional_id == profissional_id,
                    ProfissionalEstabelecimento.estabelecimento_id == estabelecimento_id,
                )
            )
        ).scalar_one_or_none()
        return achado is not None

    async def atualizar(
        self, tipo_id: int, dados: TipoAtendimentoUpdate, estabelecimento_id: int
    ) -> TipoAtendimento | None:
        tipo = await self._tipo_da_unidade(tipo_id, estabelecimento_id)
        if not tipo:
            return None
        for campo, valor in dados.model_dump(exclude_unset=True).items():
            setattr(tipo, campo, valor)
        await self.db.commit()
        await self.db.refresh(tipo)
        return tipo

    # ── Vínculo profissional ↔ tipo ──────────────────────────────

    async def _vinculavel(self, profissional_id: int, tipo_id: int, estabelecimento_id: int) -> bool:
        """Os dois lados precisam ser da unidade; senão o vínculo cruzaria unidades."""
        return await self._profissional_da_unidade(
            profissional_id, estabelecimento_id
        ) and await self._tipo_da_unidade(tipo_id, estabelecimento_id) is not None

    async def _ja_vinculado(self, profissional_id: int, tipo_id: int) -> bool:
        achado = (
            await self.db.execute(
                select(profissional_tipo_atendimentos.c.tipo_atendimento_id).where(
                    profissional_tipo_atendimentos.c.profissional_id == profissional_id,
                    profissional_tipo_atendimentos.c.tipo_atendimento_id == tipo_id,
                )
            )
        ).first()
        return achado is not None

    async def vincular_profissional(self, profissional_id: int, tipo_id: int, estabelecimento_id: int) -> bool:
        if not await self._vinculavel(profissional_id, tipo_id, estabelecimento_id):
            return False
        if not await self._ja_vinculado(profissional_id, tipo_id):
            await self.db.execute(
                insert(profissional_tipo_atendimentos).values(
                    profissional_id=profissional_id, tipo_atendimento_id=tipo_id
                )
            )
            await self.db.commit()
        return True

    async def desvincular_profissional(self, profissional_id: int, tipo_id: int, estabelecimento_id: int) -> bool:
        if not await self._vinculavel(profissional_id, tipo_id, estabelecimento_id):
            return False
        await self.db.execute(
            delete(profissional_tipo_atendimentos).where(
                profissional_tipo_atendimentos.c.profissional_id == profissional_id,
                profissional_tipo_atendimentos.c.tipo_atendimento_id == tipo_id,
            )
        )
        await self.db.commit()
        return True

    async def listar_tipos_do_profissional(
        self, profissional_id: int, estabelecimento_id: int
    ) -> list[TipoAtendimento] | None:
        """None quando o profissional não atende na unidade; só devolve tipos da unidade."""
        if not await self._profissional_da_unidade(profissional_id, estabelecimento_id):
            return None
        result = await self.db.execute(
            select(TipoAtendimento)
            .join(
                profissional_tipo_atendimentos,
                profissional_tipo_atendimentos.c.tipo_atendimento_id == TipoAtendimento.id,
            )
            .where(
                profissional_tipo_atendimentos.c.profissional_id == profissional_id,
                TipoAtendimento.estabelecimento_id == estabelecimento_id,
            )
            .order_by(TipoAtendimento.nome)
        )
        return list(result.scalars().all())

    async def listar_profissionais_do_tipo(self, tipo_id: int, estabelecimento_id: int) -> list[int] | None:
        """IDs dos profissionais vinculados ao tipo; None quando o tipo não é da unidade."""
        if not await self._tipo_da_unidade(tipo_id, estabelecimento_id):
            return None
        result = await self.db.execute(
            select(profissional_tipo_atendimentos.c.profissional_id).where(
                profissional_tipo_atendimentos.c.tipo_atendimento_id == tipo_id
            )
        )
        return [linha[0] for linha in result.all()]

    # ── Vocabulário do estabelecimento ───────────────────────────

    async def atualizar_vocabulario(
        self, estabelecimento_id: int, dados: VocabularioUpdate
    ) -> EstabelecimentoSaude | None:
        est = await self.db.get(EstabelecimentoSaude, estabelecimento_id)
        if not est:
            return None
        for campo, valor in dados.model_dump(exclude_unset=True).items():
            setattr(est, campo, valor)
        await self.db.commit()
        await self.db.refresh(est)
        return est
