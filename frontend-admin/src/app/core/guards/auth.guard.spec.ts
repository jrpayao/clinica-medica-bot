import { describe, expect, it, vi } from 'vitest';
import { Injector, runInInjectionContext, signal } from '@angular/core';
import { Router, UrlTree } from '@angular/router';
import { authGuard } from './auth.guard';
import { AuthAdminService } from '../services/auth-admin.service';

function montar(opts: { autenticado: boolean; expirado?: boolean; renovar?: 'ok' | 'sessao_invalida' | 'sem_conexao' }) {
  const auth = {
    estaAutenticado: signal(opts.autenticado),
    tokenExpirado: vi.fn(() => opts.expirado ?? false),
    renovar: vi.fn(async () => opts.renovar ?? 'ok'),
    logout: vi.fn(),
  };
  const router = {
    createUrlTree: vi.fn((cmds: unknown[], extras?: unknown) => ({ cmds, extras }) as unknown as UrlTree),
  };
  const injector = Injector.create({
    providers: [
      { provide: AuthAdminService, useValue: auth },
      { provide: Router, useValue: router },
    ],
  });
  const rodar = () => runInInjectionContext(injector, () => authGuard({} as never, {} as never));
  return { auth, router, rodar };
}

describe('authGuard', () => {
  it('sem sessão manda ao login', async () => {
    const { rodar } = montar({ autenticado: false });
    expect(await rodar()).toMatchObject({ cmds: ['/login'] });
  });

  it('token válido libera sem renovar', async () => {
    const { rodar, auth } = montar({ autenticado: true, expirado: false });
    expect(await rodar()).toBe(true);
    expect(auth.renovar).not.toHaveBeenCalled();
  });

  it('token expirado: renova e libera', async () => {
    const { rodar, auth } = montar({ autenticado: true, expirado: true, renovar: 'ok' });
    expect(await rodar()).toBe(true);
    expect(auth.renovar).toHaveBeenCalledTimes(1);
  });

  it('token expirado e refresh recusado: login com aviso de sessão expirada', async () => {
    const { rodar } = montar({ autenticado: true, expirado: true, renovar: 'sessao_invalida' });
    expect(await rodar()).toMatchObject({ cmds: ['/login'], extras: { queryParams: { expirada: 1 } } });
  });

  it('token expirado sem conexão: não derruba a sessão', async () => {
    const { rodar } = montar({ autenticado: true, expirado: true, renovar: 'sem_conexao' });
    expect(await rodar()).toBe(true);
  });
});
