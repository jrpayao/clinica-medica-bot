import { describe, it, expect, vi } from 'vitest';
import { Injector, runInInjectionContext } from '@angular/core';
import { Router } from '@angular/router';
import { authGuard } from './auth.guard';
import { AuthService } from '../services/auth.service';

function rodar(auth: Partial<AuthService>) {
  const tree = { redirect: '/auth' };
  const router = { createUrlTree: vi.fn().mockReturnValue(tree) };
  const injector = Injector.create({
    providers: [
      { provide: AuthService, useValue: auth },
      { provide: Router, useValue: router },
    ],
  });
  return { tree, resultado: runInInjectionContext(injector, () => authGuard({} as any, {} as any)) as Promise<unknown> };
}

describe('authGuard', () => {
  it('libera com sessão válida', async () => {
    const { resultado } = rodar({ sessaoValida: () => true });
    expect(await resultado).toBe(true);
  });

  it('tenta renovar quando o token expirou', async () => {
    const renovar = vi.fn().mockResolvedValue(true);
    const { resultado } = rodar({ sessaoValida: () => false, renovar });
    expect(await resultado).toBe(true);
    expect(renovar).toHaveBeenCalled();
  });

  it('redireciona para /auth sem sessão', async () => {
    const { resultado, tree } = rodar({ sessaoValida: () => false, renovar: async () => false, semConexao: (() => false) as any });
    expect(await resultado).toBe(tree);
  });

  it('sem conexão para renovar mantém a tela aberta (os tokens continuam guardados)', async () => {
    const { resultado } = rodar({ sessaoValida: () => false, renovar: async () => false, semConexao: (() => true) as any, getToken: () => 'a' });
    expect(await resultado).toBe(true);
  });

  it('sem conexão mas sem token não abre rota protegida', async () => {
    const { resultado, tree } = rodar({ sessaoValida: () => false, renovar: async () => false, semConexao: (() => true) as any, getToken: () => null });
    expect(await resultado).toBe(tree);
  });
});
