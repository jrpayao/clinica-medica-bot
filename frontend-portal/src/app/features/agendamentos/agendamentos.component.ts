import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { AgendamentoService, AtendimentoPaciente } from '../../core/services/agendamento.service';

const ROTULO_STATUS: Record<string, string> = {
  AGENDADA: 'Agendada',
  CONFIRMADA: 'Confirmada',
  REALIZADA: 'Realizada',
  CANCELADA: 'Cancelada',
};

@Component({
  selector: 'app-agendamentos',
  standalone: true,
  templateUrl: './agendamentos.component.html',
  styleUrls: ['./agendamentos.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AgendamentosComponent implements OnInit {
  readonly agendamentos = inject(AgendamentoService);
  readonly motivoCancelar = signal('');
  readonly cancelandoId = signal<number | null>(null);
  readonly confirmarCancelarId = signal<number | null>(null);
  readonly erroCancelar = signal('');

  ngOnInit(): void {
    void this.agendamentos.carregar();
  }

  /** `2026-12-01` -> `01/12/2026` (a data é do horário da unidade; sem conversão de fuso). */
  dataBR(c: AtendimentoPaciente): string {
    const [a, m, d] = c.data.split('-');
    return `${d}/${m}/${a}`;
  }

  horario(c: AtendimentoPaciente): string {
    return `${c.hora_inicio.slice(0, 5)} às ${c.hora_fim.slice(0, 5)}`;
  }

  rotuloStatus(status: string): string {
    // PRESENTE, anamnese, pagamento, espera e atendimento: tudo é "em andamento" para o paciente
    return ROTULO_STATUS[status] ?? 'Em andamento';
  }

  onMotivoInput(event: Event): void {
    this.motivoCancelar.set((event.target as HTMLInputElement).value);
  }

  abrirCancelamento(consultaId: number): void {
    this.confirmarCancelarId.set(consultaId);
    this.motivoCancelar.set('');
    this.erroCancelar.set('');
  }

  fecharCancelamento(): void {
    this.confirmarCancelarId.set(null);
    this.motivoCancelar.set('');
  }

  async confirmarCancelamento(consultaId: number): Promise<void> {
    const motivo = this.motivoCancelar().trim();
    if (motivo.length < 3) return;

    this.cancelandoId.set(consultaId);
    this.erroCancelar.set('');
    try {
      await this.agendamentos.cancelar(consultaId, motivo);
      this.confirmarCancelarId.set(null);
      this.motivoCancelar.set('');
    } catch (e: unknown) {
      const detalhe = (e as { error?: { detail?: unknown } })?.error?.detail;
      this.erroCancelar.set(
        typeof detalhe === 'string' ? detalhe : 'Não foi possível cancelar agora. Tente novamente em instantes.'
      );
    } finally {
      this.cancelandoId.set(null);
    }
  }
}
