import { describe, expect, it, vi } from 'vitest';
import { alteracoesPendentesGuard, ComAlteracoesPendentes } from './alteracoes-pendentes.guard';

function rodar(tela: ComAlteracoesPendentes, confirmar: () => boolean = () => false) {
  return alteracoesPendentesGuard(tela, {} as never, {} as never, {} as never, confirmar);
}

describe('alteracoesPendentesGuard (prontuário)', () => {
  it('sem alterações pendentes libera a saída', async () => {
    const tela = { temAlteracoesPendentes: () => false, salvarPendencias: vi.fn(async () => true) };
    expect(await rodar(tela)).toBe(true);
    expect(tela.salvarPendencias).not.toHaveBeenCalled();
  });

  it('com alterações: salva e libera quando o salvamento dá certo', async () => {
    const tela = { temAlteracoesPendentes: () => true, salvarPendencias: vi.fn(async () => true) };
    const confirmar = vi.fn(() => false);
    expect(await rodar(tela, confirmar)).toBe(true);
    expect(tela.salvarPendencias).toHaveBeenCalledTimes(1);
    expect(confirmar).not.toHaveBeenCalled();
  });

  it('salvamento falhou: pergunta antes de descartar o texto do prontuário', async () => {
    const tela = { temAlteracoesPendentes: () => true, salvarPendencias: vi.fn(async () => false) };
    const negar = vi.fn(() => false);
    expect(await rodar(tela, negar)).toBe(false);
    expect(negar).toHaveBeenCalledTimes(1);
    expect(await rodar(tela, () => true)).toBe(true);
  });
});
