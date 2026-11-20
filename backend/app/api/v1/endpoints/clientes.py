from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies import get_current_user, require_estabelecimento, require_role, require_staff
from app.core.database import get_db
from app.schemas.cliente import ClienteCreate, ClienteOut, ClienteUpdate
from app.services.cliente_service import ClienteCpfDuplicadoError, ClienteService

router = APIRouter(prefix="/clientes", tags=["Clientes"])


async def sem_medico(current_user: dict = Depends(require_staff)) -> dict:
    """Cadastro de clientes: só equipe, e MEDICO consulta os próprios pacientes em /profissional/clientes."""
    if current_user.get("role") == "MEDICO":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso restrito. Consulte seus pacientes no seu painel.",
        )
    return current_user


@router.get(
    "/",
    response_model=list[ClienteOut],
    summary="Listar clientes",
)
async def listar_clientes(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(
        require_role("ADMIN_GLOBAL", "ADMIN_ESTABELECIMENTO", "RECEPCIONISTA")
    ),
    estabelecimento_id: Annotated[int, Depends(require_estabelecimento)] = ...,
) -> list[ClienteOut]:
    service = ClienteService(db)
    return await service.listar(estabelecimento_id)


@router.get(
    "/{cliente_id}",
    response_model=ClienteOut,
    summary="Buscar cliente",
)
async def buscar_cliente(
    cliente_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(sem_medico),
    estabelecimento_id: Annotated[int, Depends(require_estabelecimento)] = ...,
) -> ClienteOut:
    service = ClienteService(db)
    cliente = await service.buscar_por_id(cliente_id, estabelecimento_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente nao encontrado")
    return cliente


@router.post(
    "/",
    response_model=ClienteOut,
    status_code=status.HTTP_201_CREATED,
    summary="Criar cliente",
)
async def criar_cliente(
    dados: ClienteCreate,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(sem_medico),
    estabelecimento_id: Annotated[int, Depends(require_estabelecimento)] = ...,
) -> ClienteOut:
    """Criar cliente. Requer token com estabelecimento_id (ex: via chat token)."""
    service = ClienteService(db)
    try:
        return await service.criar(dados, estabelecimento_id)
    except ClienteCpfDuplicadoError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.patch(
    "/{cliente_id}",
    response_model=ClienteOut,
    summary="Atualizar cliente",
)
async def atualizar_cliente(
    cliente_id: int,
    dados: ClienteUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(sem_medico),
    estabelecimento_id: Annotated[int, Depends(require_estabelecimento)] = ...,
) -> ClienteOut:
    service = ClienteService(db)
    cliente = await service.atualizar(cliente_id, dados, estabelecimento_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente nao encontrado")
    return cliente
