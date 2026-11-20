import { describe, expect, it, vi } from 'vitest';
import { Injector, runInInjectionContext } from '@angular/core';
import { HttpContext, HttpErrorResponse, HttpRequest, HttpResponse } from '@angular/common/http';
import { Router } from '@angular/router';
import { firstValueFrom, of, throwError } from 'rxjs';
import { authInterceptor } from './auth.interceptor';
import { AuthAdminService, ResultadoRenovacao } from './auth-admin.service';
import { SEM_INTERCEPTOR_DE_SESSAO } from './http-context';

function montar(token: string | null, renovar: () => Promise<ResultadoRenovacao>, novoToken = 'novo') {
  let atual = token;
  const auth = {
    getToken: () => atual,
    renovar: vi.fn(async () => {
      const r = await renovar();
      if (r === 'ok') atual = novoToken;
      return r;
    }),
    logout: vi.fn(() => { atual = null; }),
    /** simula outra requisição que já renovou o token enquanto esta estava em voo */
    trocarToken: (t: string) => { atual = t; },
  };
  const router = { navigate: vi.fn(), navigateByUrl: vi.fn() };
  const injector = Injector.create({
    providers: [
      { provide: AuthAdminService, useValue: auth },
      { provide: Router, useValue: router },
    ],
  });
  const rodar = (url: string, next: (r: HttpRequest<unknown>) => any) =>
    firstValueFrom(runInInjectionContext(injector, () => authInterceptor(new HttpRequest('GET', url), next)));
  return { auth, router, rodar };
}
const erro = (status: number, url = '/v1/x') => throwError(() => new HttpErrorResponse({ status, url }));
const ok = () => of(new HttpResponse({ status: 200 }));

describe('authInterceptor', () => {
  it('anexa o token quando existe', async () => {
    const { rodar } = montar('abc', async () => 'ok');
    const next = vi.fn().mockReturnValue(ok());
    await rodar('/v1/clientes', next);
    expect(next.mock.calls[0][0].headers.get('Authorization')).toBe('Bearer abc');
  });

  it('em 401 renova uma vez e repete a chamada com o token novo', async () => {
    const { rodar, auth } = montar('velho', async () => 'ok');
    const next = vi.fn().mockReturnValueOnce(erro(401)).mockReturnValueOnce(ok());
    const res = await rodar('/v1/clientes', next);
    expect(res).toBeInstanceOf(HttpResponse);
    expect(auth.renovar).toHaveBeenCalledTimes(1);
    expect(next.mock.calls[1][0].headers.get('Authorization')).toBe('Bearer novo');
  });

  it('se o token já foi trocado por outra requisição, repete direto sem renovar de novo', async () => {
    const { rodar, auth } = montar('velho', async () => 'ok');
    const next = vi.fn()
      .mockImplementationOnce(() => { auth.trocarToken('mais-novo'); return erro(401); })
      .mockReturnValueOnce(ok());
    await rodar('/v1/clientes', next);
    expect(auth.renovar).not.toHaveBeenCalled();
    expect(next.mock.calls[1][0].headers.get('Authorization')).toBe('Bearer mais-novo');
  });

  it('refresh recusado (sessão inválida): encerra a sessão e vai ao login com aviso de expiração', async () => {
    const { rodar, auth, router } = montar('velho', async () => 'sessao_invalida');
    const next = vi.fn().mockReturnValue(erro(401));
    await expect(rodar('/v1/clientes', next)).rejects.toBeInstanceOf(HttpErrorResponse);
    expect(auth.logout).toHaveBeenCalled();
    expect(router.navigate).toHaveBeenCalledWith(['/login'], { queryParams: { expirada: 1 } });
  });

  it('sem conexão para renovar: mantém a sessão, não vai ao login e propaga o erro', async () => {
    const { rodar, auth, router } = montar('velho', async () => 'sem_conexao');
    const next = vi.fn().mockReturnValue(erro(401));
    await expect(rodar('/v1/clientes', next)).rejects.toBeInstanceOf(HttpErrorResponse);
    expect(auth.logout).not.toHaveBeenCalled();
    expect(router.navigate).not.toHaveBeenCalled();
  });

  it.each(['/v1/auth/login', '/v1/auth/refresh'])('%s nunca dispara renovação', async (url) => {
    const { rodar, auth } = montar('velho', async () => 'ok');
    const next = vi.fn().mockReturnValue(erro(401, url));
    await expect(rodar(url, next)).rejects.toBeInstanceOf(HttpErrorResponse);
    expect(auth.renovar).not.toHaveBeenCalled();
  });

  it.each([403, 404, 500, 0])('status %s não dispara renovação', async (status) => {
    const { rodar, auth } = montar('abc', async () => 'ok');
    const next = vi.fn().mockReturnValue(erro(status));
    await expect(rodar('/v1/clientes', next)).rejects.toBeInstanceOf(HttpErrorResponse);
    expect(auth.renovar).not.toHaveBeenCalled();
  });

  it('chamada marcada (reemissão de escopo) não leva token do interceptor e nunca dispara renovação', async () => {
    const { auth } = montar('velho', async () => 'ok');
    const injector = Injector.create({
      providers: [
        { provide: AuthAdminService, useValue: auth },
        { provide: Router, useValue: { navigate: vi.fn() } },
      ],
    });
    const req = new HttpRequest('POST', '/v1/admin/selecionar-estabelecimento', {}, {
      context: new HttpContext().set(SEM_INTERCEPTOR_DE_SESSAO, true),
    });
    const next = vi.fn().mockReturnValue(erro(401));
    await expect(
      firstValueFrom(runInInjectionContext(injector, () => authInterceptor(req, next))),
    ).rejects.toBeInstanceOf(HttpErrorResponse);
    expect(next.mock.calls[0][0].headers.has('Authorization')).toBe(false);
    expect(auth.renovar).not.toHaveBeenCalled();
  });

  it('sem token, a chamada segue sem Authorization', async () => {
    const { rodar } = montar(null, async () => 'ok');
    const next = vi.fn().mockReturnValue(ok());
    await rodar('/v1/auth/login', next);
    expect(next.mock.calls[0][0].headers.has('Authorization')).toBe(false);
  });
});
