import { describe, it, expect, vi } from 'vitest';
import { Injector } from '@angular/core';
import { of, throwError } from 'rxjs';
import { AgendamentoService, AtendimentoPaciente } from './agendamento.service';
import { ApiService } from './api.service';

const consulta = (id: number, extra: Partial<AtendimentoPaciente> = {}): AtendimentoPaciente => ({
  id, data: '2026-12-01', hora_inicio: '09:00:00', hora_fim: '09:30:00',
  profissional_nome: 'Dra. Ana', especialidade_nome: 'Cardiologia', modalidade: 'PRESENCIAL',
  status: 'AGENDADA', pode_cancelar: true, ...extra,
});

function criar(api: Partial<Record<'get' | 'post', ReturnType<typeof vi.fn>>>) {
  return Injector.create({
    providers: [
      { provide: ApiService, useValue: api },
      { provide: AgendamentoService, useClass: AgendamentoService, deps: [] },
    ],
  }).get(AgendamentoService);
}

describe('AgendamentoService', () => {
  it('carrega /paciente/atendimentos', async () => {
    const get = vi.fn().mockReturnValue(of([consulta(1), consulta(2)]));
    const svc = criar({ get });
    await svc.carregar();
    expect(get).toHaveBeenCalledWith('/paciente/atendimentos');
    expect(svc.consultas()).toHaveLength(2);
    expect(svc.carregando()).toBe(false);
    expect(svc.erro()).toBe('');
  });

  it('mostra erro quando o carregamento falha', async () => {
    const svc = criar({ get: vi.fn().mockReturnValue(throwError(() => ({ status: 500 }))) });
    await svc.carregar();
    expect(svc.erro()).not.toBe('');
    expect(svc.carregando()).toBe(false);
  });

  it('cancelar envia o motivo e atualiza a consulta com a resposta do servidor', async () => {
    const get = vi.fn().mockReturnValue(of([consulta(1), consulta(2)]));
    const post = vi.fn().mockReturnValue(of(consulta(1, { status: 'CANCELADA', pode_cancelar: false })));
    const svc = criar({ get, post });
    await svc.carregar();
    await svc.cancelar(1, 'imprevisto');
    expect(post).toHaveBeenCalledWith('/paciente/atendimentos/1/cancelar', { motivo: 'imprevisto' });
    expect(svc.consultas()[0].status).toBe('CANCELADA');
    expect(svc.consultas()[1].status).toBe('AGENDADA');
  });
});
