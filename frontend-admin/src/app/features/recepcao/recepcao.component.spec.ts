import { afterEach, describe, expect, it, vi } from 'vitest';
import { Injector, runInInjectionContext } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { of, throwError } from 'rxjs';
import { ApiService } from '../../core/services/api.service';
import { ToastService } from '../../core/services/toast.service';
import { VocabularioService } from '../../core/services/vocabulario.service';
import { RecepcaoComponent } from './recepcao.component';

function montar(get: ReturnType<typeof vi.fn>) {
  const injector = Injector.create({
    providers: [
      { provide: ApiService, useValue: { get } },
      { provide: ToastService, useValue: { sucesso: vi.fn(), erro: vi.fn() } },
      { provide: VocabularioService, useValue: {} },
      { provide: ActivatedRoute, useValue: { snapshot: { data: {} } } },
    ],
  });
  return runInInjectionContext(injector, () => new RecepcaoComponent());
}

afterEach(() => vi.useRealTimers());

describe('RecepcaoComponent — data do painel', () => {
  it('recalcula "hoje" a cada carga: a tela aberta na virada do dia passa a pedir o dia novo', async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 10, 19, 23, 59, 0));
    const get = vi.fn(() => of({ atendimentos: [], resumo: {} }));
    const c = montar(get);

    await c.carregar();
    vi.setSystemTime(new Date(2026, 10, 20, 0, 1, 0));
    await c.carregar(true);

    expect(get.mock.calls[0][0]).toContain('data=2026-11-19');
    expect(get.mock.calls[1][0]).toContain('data=2026-11-20');
    expect(c.hoje().getDate()).toBe(20);
  });

  it('atualização automática que falha mostra aviso discreto sem apagar a fila exibida', async () => {
    const get = vi.fn()
      .mockReturnValueOnce(of({ atendimentos: [{ atendimento_id: 1 }], resumo: {} }))
      .mockReturnValueOnce(throwError(() => new Error('rede')));
    const c = montar(get);
    await c.carregar();
    expect(c.atualizacaoFalhou()).toBe(false);

    await c.carregar(true);
    expect(c.atualizacaoFalhou()).toBe(true);
    expect(c.atendimentos().length).toBe(1);
    expect(c.falhou()).toBe(false);
  });

  it('uma atualização bem-sucedida limpa o aviso', async () => {
    const get = vi.fn()
      .mockReturnValueOnce(throwError(() => new Error('rede')))
      .mockReturnValueOnce(of({ atendimentos: [], resumo: {} }));
    const c = montar(get);
    await c.carregar(true);
    expect(c.atualizacaoFalhou()).toBe(true);
    await c.carregar(true);
    expect(c.atualizacaoFalhou()).toBe(false);
  });
});
