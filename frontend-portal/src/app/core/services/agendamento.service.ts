import { Injectable, inject, signal } from '@angular/core';
import { ApiService } from './api.service';
import { firstValueFrom } from 'rxjs';

/** Consulta do paciente (GET /v1/paciente/atendimentos). */
export interface AtendimentoPaciente {
  id: number;
  data: string;
  hora_inicio: string;
  hora_fim: string;
  profissional_nome: string;
  especialidade_nome: string;
  modalidade: string;
  status: string;
  pode_cancelar: boolean;
}

@Injectable({ providedIn: 'root' })
export class AgendamentoService {
  private readonly api = inject(ApiService);

  readonly consultas = signal<AtendimentoPaciente[]>([]);
  readonly carregando = signal(false);
  readonly erro = signal('');

  async carregar(): Promise<void> {
    this.carregando.set(true);
    this.erro.set('');
    try {
      this.consultas.set(await firstValueFrom(this.api.get<AtendimentoPaciente[]>('/paciente/atendimentos')));
    } catch {
      this.erro.set('Não foi possível carregar seus agendamentos agora. Tente novamente em instantes.');
    } finally {
      this.carregando.set(false);
    }
  }

  async cancelar(consultaId: number, motivo: string): Promise<void> {
    const atualizada = await firstValueFrom(
      this.api.post<AtendimentoPaciente>(`/paciente/atendimentos/${consultaId}/cancelar`, { motivo })
    );
    this.consultas.update((lista) => lista.map((c) => (c.id === consultaId ? atualizada : c)));
  }
}
