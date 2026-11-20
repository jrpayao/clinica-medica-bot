"""Fábrica de dados para testes que usam o banco real (fixture db_session, com rollback ao final)."""

import itertools
import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.atendimento import Atendimento, AtendimentoCanal, AtendimentoStatus, AtendimentoTipo
from app.models.cliente import Cliente
from app.models.convenio import Convenio
from app.models.especialidade import Especialidade
from app.models.estabelecimento import EstabelecimentoSaude, TipoEstabelecimento
from app.models.licenca import Licenca, LicencaStatus
from app.models.profissional import Profissional
from app.models.profissional_estabelecimento import ProfissionalEstabelecimento
from app.models.slot import Slot, SlotStatus

_seq = itertools.count(1)

# Unidades criadas pelo teste em andamento (zerado a cada teste em conftest.py)
UNIDADES_DO_TESTE: list[int] = []


async def nas_unidades_do_teste(rotina, *args, **kwargs):
    """Roda uma rotina de job só nas unidades criadas pelo teste, somando os resultados.

    O banco de desenvolvimento tem dados de demonstração; sem isto, o job os alcançaria também.
    """
    total = None
    for unidade in list(UNIDADES_DO_TESTE):
        parcial = await rotina(*args, estabelecimento_id=unidade, **kwargs)
        if total is None:
            total = parcial
        elif isinstance(parcial, dict):
            total = {chave: total[chave] + valor for chave, valor in parcial.items()}
        else:
            total += parcial
    return total


def _unico(tamanho: int) -> str:
    return str(uuid.uuid4().int)[:tamanho]


def cpf_valido() -> str:
    """CPF com dígitos verificadores corretos."""
    base = [int(c) for c in _unico(9)]
    for _ in range(2):
        soma = sum(d * p for d, p in zip(base, range(len(base) + 1, 1, -1)))
        base.append((soma * 10) % 11 % 10)
    return "".join(map(str, base))


async def criar_estabelecimento(db: AsyncSession, **campos) -> EstabelecimentoSaude:
    est = EstabelecimentoSaude(
        nome=campos.pop("nome", "Clínica Teste"),
        cnpj=_unico(14),
        slug=f"teste-{uuid.uuid4().hex[:12]}",
        tipo=TipoEstabelecimento.CLINICA,
        email=campos.pop("email", "recepcao@teste.com"),
        **campos,
    )
    db.add(est)
    await db.flush()
    UNIDADES_DO_TESTE.append(est.id)
    db.add(Licenca(estabelecimento_id=est.id, plano="pro", status=LicencaStatus.ATIVA))
    await db.flush()
    return est


def cabecalho(est: EstabelecimentoSaude, role: str = "ADMIN_ESTABELECIMENTO", **extras) -> dict:
    """Authorization de um usuario da unidade, para chamadas HTTP nos testes."""
    from app.core.security import create_access_token

    claims = {"sub": "1", "role": role, "estabelecimento_id": est.id, **extras}
    if role == "PACIENTE_EXTERNO" and "cliente_id" in claims:
        claims["sub"] = f"cliente:{claims.pop('cliente_id')}"  # identidade opaca do paciente (T168)
    token = create_access_token(claims)
    return {"Authorization": f"Bearer {token}"}


async def criar_especialidade(db: AsyncSession, est: EstabelecimentoSaude, nome="Cardiologia") -> Especialidade:
    esp = Especialidade(nome=nome, estabelecimento_id=est.id)
    db.add(esp)
    await db.flush()
    return esp


async def criar_profissional(
    db: AsyncSession, est: EstabelecimentoSaude, esp: Especialidade, nome="Dra. Ana Lima", **campos
) -> Profissional:
    prof = Profissional(
        nome=nome,
        registro_profissional=f"T{_unico(10)}",
        especialidade_id=esp.id,
        telefone=campos.pop("telefone", "11988880000"),
        email=campos.pop("email", "ana@teste.com"),
        **campos,
    )
    db.add(prof)
    await db.flush()
    db.add(ProfissionalEstabelecimento(profissional_id=prof.id, estabelecimento_id=est.id))
    await db.flush()
    return prof


async def criar_convenio(db: AsyncSession, est: EstabelecimentoSaude, nome="Unimed") -> Convenio:
    conv = Convenio(nome=nome, estabelecimento_id=est.id)
    db.add(conv)
    await db.flush()
    return conv


async def criar_cliente(db: AsyncSession, est: EstabelecimentoSaude, nome="Maria Souza", **campos) -> Cliente:
    cliente = Cliente(
        nome=nome,
        cpf=campos.pop("cpf", None) or cpf_valido(),
        telefone=campos.pop("telefone", f"119{_unico(8)}"),
        email=campos.pop("email", "maria@teste.com"),
        estabelecimento_id=est.id,
        **campos,
    )
    db.add(cliente)
    await db.flush()
    return cliente


async def criar_slot(
    db: AsyncSession,
    est: EstabelecimentoSaude,
    prof: Profissional,
    dias: int = 3,
    hora: time | None = None,
    status: SlotStatus = SlotStatus.DISPONIVEL,
    data: date | None = None,
) -> Slot:
    """Slot futuro por padrão; cada chamada sem `hora` usa um horário diferente."""
    if hora is None:
        n = next(_seq)
        hora = time(8 + (n // 2) % 10, 30 * (n % 2))
    inicio = hora
    # aritmetica de datetime: vale em qualquer hora; perto da meia-noite o fim fica em 23:59 (time nao passa do dia)
    fim_dt = datetime.combine(date.min, inicio) + timedelta(minutes=30)
    fim = time(23, 59) if fim_dt.date() != date.min else fim_dt.time()
    slot = Slot(
        profissional_id=prof.id,
        data=data or (date.today() + timedelta(days=dias)),
        hora_inicio=inicio,
        hora_fim=fim,
        status=status,
        estabelecimento_id=est.id,
    )
    db.add(slot)
    await db.flush()
    return slot


async def criar_atendimento(
    db: AsyncSession,
    slot: Slot,
    cliente: Cliente,
    prof: Profissional,
    status: AtendimentoStatus = AtendimentoStatus.AGENDADA,
    **campos,
) -> Atendimento:
    slot.status = SlotStatus.AGENDADO
    atendimento = Atendimento(
        slot_id=slot.id,
        cliente_id=cliente.id,
        profissional_id=prof.id,
        especialidade_id=prof.especialidade_id,
        tipo=AtendimentoTipo.EXTERNO,
        status=status,
        canal_origem=campos.pop("canal_origem", AtendimentoCanal.PORTAL),
        estabelecimento_id=slot.estabelecimento_id,
        **campos,
    )
    db.add(atendimento)
    await db.flush()
    return atendimento


class RedisFalso:
    """Redis em memória com o subconjunto usado pelos serviços (get/set/delete)."""

    def __init__(self) -> None:
        self.dados: dict[str, str] = {}
        self.ttl: dict[str, int | None] = {}

    async def get(self, chave: str):
        return self.dados.get(chave)

    async def set(self, chave: str, valor: str, ex: int | None = None, nx: bool = False):
        if nx and chave in self.dados:
            return None
        self.dados[chave] = valor
        self.ttl[chave] = ex
        return True

    async def incr(self, chave: str) -> int:
        total = int(self.dados.get(chave, 0)) + 1
        self.dados[chave] = str(total)
        return total

    async def expire(self, chave: str, segundos: int, nx: bool = False) -> bool:
        if nx and self.ttl.get(chave) is not None:
            return False
        self.ttl[chave] = segundos
        return chave in self.dados

    async def getdel(self, chave: str):
        self.ttl.pop(chave, None)
        return self.dados.pop(chave, None)

    def pipeline(self, transaction: bool = True):
        return _PipelineFalso(self)

    async def delete(self, *chaves: str):
        for chave in chaves:
            self.dados.pop(chave, None)
        return len(chaves)


class _PipelineFalso:
    """Pipeline do RedisFalso: enfileira incr/expire e executa em sequência."""

    def __init__(self, redis: "RedisFalso") -> None:
        self._redis = redis
        self._fila: list = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    def incr(self, chave: str):
        self._fila.append(self._redis.incr(chave))

    def expire(self, chave: str, segundos: int, nx: bool = False):
        self._fila.append(self._redis.expire(chave, segundos, nx=nx))

    async def execute(self):
        return [await op for op in self._fila]


def com_pipeline(redis):
    """Dá a um Redis AsyncMock o pipeline síncrono (async context manager) que o código usa."""
    from unittest.mock import AsyncMock, MagicMock

    pipe = MagicMock()
    pipe.execute = AsyncMock(return_value=[1, 1])
    pipe.__aenter__ = AsyncMock(return_value=pipe)
    pipe.__aexit__ = AsyncMock(return_value=False)
    redis.pipeline = MagicMock(return_value=pipe)
    return redis


class Caixa:
    """Coleta mensagens enviadas (WhatsApp ou e-mail) no lugar do provedor real."""

    def __init__(self, sucesso: bool = True) -> None:
        self.sucesso = sucesso
        self.enviadas: list[tuple] = []

    async def __call__(self, *args, **kwargs) -> bool:
        self.enviadas.append(args or tuple(kwargs.values()))
        return self.sucesso

    @property
    def textos(self) -> list[str]:
        return [str(envio[-1]) for envio in self.enviadas]
