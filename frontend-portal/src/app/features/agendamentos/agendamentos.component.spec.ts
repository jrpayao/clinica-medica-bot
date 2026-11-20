import { describe, it, expect, vi } from 'vitest';
import { Injector, signal } from '@angular/core';
import { AgendamentosComponent } from './agendamentos.component';
import { AgendamentoService } from '../../core/services/agendamento.service';

function criar(cancelar: ReturnType<typeof vi.fn>) {
  const svc = { consultas: signal([]), carregando: signal(false), erro: signal(''), carregar: vi.fn(), cancelar };
  const injector = Injector.create({
    providers: [
      { provide: AgendamentoService, useValue: svc },
      { provide: AgendamentosComponent, useClass: AgendamentosComponent, deps: [] },
    ],
  });
  return { comp: injector.get(AgendamentosComponent), svc };
}

describe('AgendamentosComponent', () => {
  it('carrega as consultas ao iniciar', () => {
    const { comp, svc } = criar(vi.fn());
    comp.ngOnInit();
    expect(svc.carregar).toHaveBeenCalled();
  });

  it('confirmarCancelamento cancela e limpa o estado', async () => {
    const cancelar = vi.fn().mockResolvedValue(undefined);
    const { comp } = criar(cancelar);
    comp.abrirCancelamento(5);
    comp.motivoCancelar.set(' febre ');
    await comp.confirmarCancelamento(5);
    expect(cancelar).toHaveBeenCalledWith(5, 'febre');
    expect(comp.erroCancelar()).toBe('');
    expect(comp.cancelandoId()).toBeNull();
  });

  it('confirmarCancelamento mostra o motivo do servidor quando falha', async () => {
    const cancelar = vi.fn().mockRejectedValue({ error: { detail: 'Esta consulta não pode mais ser cancelada pelo portal.' } });
    const { comp } = criar(cancelar);
    comp.motivoCancelar.set('febre');
    await comp.confirmarCancelamento(5);
    expect(comp.erroCancelar()).toBe('Esta consulta não pode mais ser cancelada pelo portal.');
    expect(comp.cancelandoId()).toBeNull();
  });
});
