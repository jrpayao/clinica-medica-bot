import { describe, expect, it } from 'vitest';
import { Injector, runInInjectionContext, signal } from '@angular/core';
import { Router, UrlTree } from '@angular/router';
import { perfilGuard } from './perfil.guard';
import { AuthAdminService } from '../services/auth-admin.service';

function rodar(role: string | null, url: string, estabelecimentoId: number | null = null) {
  const auth = {
    usuario: signal(role ? { role } : null),
    estabelecimentoAtivoId: signal(estabelecimentoId),
  };
  const router = { createUrlTree: (cmds: unknown[]) => ({ cmds }) as unknown as UrlTree };
  const injector = Injector.create({
    providers: [
      { provide: AuthAdminService, useValue: auth },
      { provide: Router, useValue: router },
    ],
  });
  return runInInjectionContext(injector, () => perfilGuard({} as never, { url } as never));
}

describe('perfilGuard', () => {
  it('libera rota do perfil', () => {
    expect(rodar('ADMIN_ESTABELECIMENTO', '/dashboard')).toBe(true);
  });

  it('ADMIN_ESTABELECIMENTO digitando /auditoria vai ao dashboard', () => {
    expect(rodar('ADMIN_ESTABELECIMENTO', '/auditoria')).toMatchObject({ cmds: ['/dashboard'] });
  });

  it('sem usuário vai ao login', () => {
    expect(rodar(null, '/dashboard')).toMatchObject({ cmds: ['/login'] });
  });
});
