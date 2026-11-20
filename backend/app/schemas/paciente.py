"""Schemas da área própria do paciente (/v1/paciente/*)."""

from datetime import date, time

from pydantic import BaseModel, ConfigDict, Field

from app.models.atendimento import AtendimentoStatus
from app.models.teleconsulta import Modalidade


class AtendimentoPacienteOut(BaseModel):
    """Consulta do paciente, já com o que o portal exibe: data e hora do horário, não a data de criação."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    data: date
    hora_inicio: time
    hora_fim: time
    profissional_nome: str
    especialidade_nome: str
    modalidade: Modalidade
    status: AtendimentoStatus
    pode_cancelar: bool = Field(description="Verdadeiro enquanto a consulta ainda não começou e não foi atendida")


class CancelamentoPacienteIn(BaseModel):
    motivo: str = Field(..., min_length=3, max_length=500)
