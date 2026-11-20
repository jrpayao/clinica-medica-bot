import { describe, it, expect, vi } from 'vitest';
import { Injector, runInInjectionContext } from '@angular/core';
import { HttpRequest, HttpResponse, HttpErrorResponse } from '@angular/common/http';
import { Router } from '@angular/router';
import { firstValueFrom, of, throwError } from 'rxjs';
import { authInterceptor } from './auth.interceptor';
import { AuthService } from '../services/auth.service';

function montar(token: string | null, renovar: () => Promise<boolean>, novoToken = 'novo', semConexao = false) {
  let atual = token;
  const auth = {
    getToken: () => atual,
    renovar: vi.fn(async () => {
      const ok = await renovar();
      if (ok) atual = novoToken;
      return ok;
    }),
    logout: vi.fn(() => { atual = null; }),
    semConexao: vi.fn(() => semConexao),
  };
  const router = { navigateByUrl: vi.fn() };
  const injector = Injector.create({
    providers: [
      { provide: AuthService, useValue: auth },
      { provide: Router, useValue: router },
    ],
  });
  const rodar = (url: string, next: (r: HttpRequest<unknown>) => any) =>
    firstValueFrom(runInInjectionContext(injector, () => authInterceptor(new HttpRequest('GET', url), next)));
  return { auth, router, rodar };
}
const erro401 = (url: string) => throwError(() => new HttpErrorResponse({ status: 401, url }));

describe('authInterceptor', () => {
  it('anexa o token quando existe', async () => {
    const { rodar } = montar('abc', async () => true);
    const next = vi.fn().mockReturnValue(of(new HttpResponse({ status: 200 })));
    await rodar('/v1/paciente/atendimentos', next);
    expect(next.mock.calls[0][0].headers.get('Authorization')).toBe('Bearer abc');
  });

  it('em 401 renova uma vez e repete a chamada com o token novo', async () => {
    const { rodar, auth } = montar('velho', async () => true);
    const next = vi.fn()
      .mockReturnValueOnce(erro401('/v1/paciente/atendimentos'))
      .mockReturnValueOnce(of(new HttpResponse({ status: 200 })));
    const res = await rodar('/v1/paciente/atendimentos', next);
    expect(res).toBeInstanceOf(HttpResponse);
    expect(auth.renovar).toHaveBeenCalledTimes(1);
    expect(next.mock.calls[1][0].headers.get('Authorization')).toBe('Bearer novo');
  });

  it('se a renovação falha, limpa a sessão e vai para /auth', async () => {
    const { rodar, auth, router } = montar('velho', async () => false);
    const next = vi.fn().mockReturnValue(erro401('/v1/paciente/atendimentos'));
    await expect(rodar('/v1/paciente/atendimentos', next)).rejects.toBeInstanceOf(HttpErrorResponse);
    expect(auth.logout).toHaveBeenCalled();
    expect(router.navigateByUrl).toHaveBeenCalledWith('/auth');
  });

  it('se a renovação falha por falta de conexão, não encerra a sessão nem vai ao login', async () => {
    const { rodar, auth, router } = montar('velho', async () => false, 'novo', true);
    const next = vi.fn().mockReturnValue(erro401('/v1/paciente/atendimentos'));
    await expect(rodar('/v1/paciente/atendimentos', next)).rejects.toBeInstanceOf(HttpErrorResponse);
    expect(auth.logout).not.toHaveBeenCalled();
    expect(router.navigateByUrl).not.toHaveBeenCalled();
  });

  it('no chat, se a renovação falha, segue anônimo sem redirecionar', async () => {
    const { rodar, auth, router } = montar('velho', async () => false);
    const next = vi.fn()
      .mockReturnValueOnce(erro401('/v1/chat/sessao'))
      .mockReturnValueOnce(of(new HttpResponse({ status: 201 })));
    await rodar('/v1/chat/sessao', next);
    expect(auth.logout).toHaveBeenCalled();
    expect(router.navigateByUrl).not.toHaveBeenCalled();
    expect(next.mock.calls[1][0].headers.has('Authorization')).toBe(false);
  });

  it('não tenta renovar em chamadas /auth/ (evita laço)', async () => {
    const { rodar, auth } = montar('velho', async () => true);
    const next = vi.fn().mockReturnValue(erro401('/v1/auth/refresh'));
    await expect(rodar('/v1/auth/refresh', next)).rejects.toBeInstanceOf(HttpErrorResponse);
    expect(auth.renovar).not.toHaveBeenCalled();
  });
});
