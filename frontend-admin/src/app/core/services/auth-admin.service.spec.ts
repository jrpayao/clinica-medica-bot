import { beforeEach, describe, expect, it, vi } from 'vitest';
import { Injector } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { of, throwError } from 'rxjs';
import { ApiService } from './api.service';
import { AuthAdminService } from './auth-admin.service';

/** JWT de teste com payload em base64url, como o backend emite. */
function jwt(payload: object): string {
  const b64url = (s: string) =>
    btoa(String.fromCharCode(...new TextEncoder().encode(s)))
      .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  return `${b64url('{"alg":"HS256"}')}.${b64url(JSON.stringify(payload))}.sig`;
}
const futuro = () => Math.floor(Date.now() / 1000) + 900;

function montar(api: Partial<Record<'post' | 'get', ReturnType<typeof vi.fn>>> = {}) {
  const apiMock = { post: vi.fn(), get: vi.fn(), ...api };
  const injector = Injector.create({
    providers: [{ provide: ApiService, useValue: apiMock }, { provide: AuthAdminService }],
  });
  return { api: apiMock, auth: injector.get(AuthAdminService) };
}

const erroHttp = (status: number) => throwError(() => new HttpErrorResponse({ status }));

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe('AuthAdminService — decodificação do token', () => {
  it('lê o perfil de um token base64url (caracteres - e _) em vez de cair em ADMIN', () => {
    const token = jwt({ sub: '9', nome: '>>>???~~~', email: 'a@b.com', role: 'ADMIN_ESTABELECIMENTO', exp: futuro() });
    expect(token.split('.')[1]).toMatch(/[-_]/);
    localStorage.setItem('admin_token', token);
    const { auth } = montar();
    expect(auth.usuario()?.role).toBe('ADMIN_ESTABELECIMENTO');
    expect(auth.usuario()?.nome).toBe('>>>???~~~');
  });

  it('token ilegível guardado: encerra a sessão em vez de virar ADMIN', () => {
    localStorage.setItem('admin_token', 'isto-nao-e-um-jwt');
    localStorage.setItem('admin_refresh_token', 'r');
    const { auth } = montar();
    expect(auth.usuario()).toBeNull();
    expect(auth.estaAutenticado()).toBe(false);
    expect(localStorage.getItem('admin_token')).toBeNull();
    expect(localStorage.getItem('admin_refresh_token')).toBeNull();
  });

  it('login guarda o access e o refresh token', async () => {
    const access = jwt({ sub: '1', role: 'RECEPCIONISTA', exp: futuro() });
    const { auth, api } = montar();
    api.post.mockReturnValue(of({ access_token: access, refresh_token: 'refresh-1', token_type: 'bearer' }));
    await auth.login('a@b.com', 'x');
    expect(localStorage.getItem('admin_token')).toBe(access);
    expect(localStorage.getItem('admin_refresh_token')).toBe('refresh-1');
    expect(auth.usuario()?.role).toBe('RECEPCIONISTA');
  });

  it('login com token ilegível falha e não deixa sessão', async () => {
    const { auth, api } = montar();
    api.post.mockReturnValue(of({ access_token: 'lixo', refresh_token: 'r', token_type: 'bearer' }));
    await expect(auth.login('a@b.com', 'x')).rejects.toBeTruthy();
    expect(auth.estaAutenticado()).toBe(false);
    expect(localStorage.getItem('admin_token')).toBeNull();
  });
});

describe('AuthAdminService.renovar', () => {
  const velho = () => jwt({ sub: '1', role: 'ADMIN_ESTABELECIMENTO', estabelecimento_id: 3, exp: futuro() - 1000 });
  const novo = () => jwt({ sub: '1', role: 'ADMIN_ESTABELECIMENTO', estabelecimento_id: 3, exp: futuro() });

  function comSessao() {
    localStorage.setItem('admin_token', velho());
    localStorage.setItem('admin_refresh_token', 'refresh-velho');
    return montar();
  }

  it('troca o par de tokens e devolve ok', async () => {
    const { auth, api } = comSessao();
    const t = novo();
    api.post.mockReturnValue(of({ access_token: t, refresh_token: 'refresh-novo', token_type: 'bearer' }));
    expect(await auth.renovar()).toBe('ok');
    expect(api.post).toHaveBeenCalledWith('/auth/refresh', { refresh_token: 'refresh-velho' });
    expect(auth.getToken()).toBe(t);
    expect(localStorage.getItem('admin_refresh_token')).toBe('refresh-novo');
  });

  it('chamadas simultâneas compartilham um único refresh', async () => {
    const { auth, api } = comSessao();
    api.post.mockReturnValue(of({ access_token: novo(), refresh_token: 'n', token_type: 'bearer' }));
    const [a, b, c] = await Promise.all([auth.renovar(), auth.renovar(), auth.renovar()]);
    expect([a, b, c]).toEqual(['ok', 'ok', 'ok']);
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it.each([400, 401])('refresh recusado com %s encerra a sessão', async (status) => {
    const { auth, api } = comSessao();
    api.post.mockReturnValue(erroHttp(status));
    expect(await auth.renovar()).toBe('sessao_invalida');
    expect(auth.estaAutenticado()).toBe(false);
    expect(localStorage.getItem('admin_refresh_token')).toBeNull();
  });

  it.each([0, 500, 502, 503])('falha de rede/servidor (%s) mantém a sessão e sinaliza sem conexão', async (status) => {
    const { auth, api } = comSessao();
    api.post.mockReturnValue(erroHttp(status));
    expect(await auth.renovar()).toBe('sem_conexao');
    expect(auth.estaAutenticado()).toBe(true);
    expect(localStorage.getItem('admin_refresh_token')).toBe('refresh-velho');
    expect(auth.semConexao()).toBe(true);
  });

  it('um refresh bem-sucedido depois apaga o aviso de sem conexão', async () => {
    const { auth, api } = comSessao();
    api.post.mockReturnValueOnce(erroHttp(0));
    await auth.renovar();
    api.post.mockReturnValueOnce(of({ access_token: novo(), refresh_token: 'n', token_type: 'bearer' }));
    await auth.renovar();
    expect(auth.semConexao()).toBe(false);
  });

  it('sem refresh token guardado, a sessão é inválida', async () => {
    localStorage.setItem('admin_token', velho());
    const { auth, api } = montar();
    expect(await auth.renovar()).toBe('sessao_invalida');
    expect(api.post).not.toHaveBeenCalled();
  });

  it('ADMIN_GLOBAL dentro de uma unidade: refresh devolve token global, então o escopo é reaplicado', async () => {
    const escopado = jwt({ sub: '1', role: 'ADMIN_GLOBAL', estabelecimento_id: 5, exp: futuro() - 1000 });
    const global = jwt({ sub: '1', role: 'ADMIN_GLOBAL', exp: futuro() });
    const reescopado = jwt({ sub: '1', role: 'ADMIN_GLOBAL', estabelecimento_id: 5, exp: futuro() });
    localStorage.setItem('admin_token', escopado);
    localStorage.setItem('admin_refresh_token', 'r');
    const { auth, api } = montar();
    api.post
      .mockReturnValueOnce(of({ access_token: global, refresh_token: 'r2', token_type: 'bearer' }))
      .mockReturnValueOnce(of({ access_token: reescopado, token_type: 'bearer', estabelecimento_id: 5 }));
    expect(await auth.renovar()).toBe('ok');
    expect(api.post).toHaveBeenNthCalledWith(2, '/admin/selecionar-estabelecimento', { estabelecimento_id: 5 }, expect.objectContaining({ headers: { Authorization: `Bearer ${global}` } }));
    expect(auth.usuario()?.estabelecimentoId).toBe(5);
    expect(auth.getToken()).toBe(reescopado);
  });

  it('profissional que trocou de unidade: o escopo anterior é reaplicado', async () => {
    const outraUnidade = jwt({ sub: '2', role: 'MEDICO', estabelecimento_id: 8, exp: futuro() - 1000 });
    const original = jwt({ sub: '2', role: 'MEDICO', estabelecimento_id: 1, exp: futuro() });
    const reescopado = jwt({ sub: '2', role: 'MEDICO', estabelecimento_id: 8, exp: futuro() });
    localStorage.setItem('admin_token', outraUnidade);
    localStorage.setItem('admin_refresh_token', 'r');
    const { auth, api } = montar();
    api.post
      .mockReturnValueOnce(of({ access_token: original, refresh_token: 'r2', token_type: 'bearer' }))
      .mockReturnValueOnce(of({ access_token: reescopado }));
    expect(await auth.renovar()).toBe('ok');
    expect(api.post).toHaveBeenNthCalledWith(2, '/profissional/selecionar-unidade', { estabelecimento_id: 8 }, expect.anything());
    expect(auth.usuario()?.estabelecimentoId).toBe(8);
  });
});

describe('AuthAdminService.renovar — falha ao reaplicar a unidade', () => {
  const escopado = () => jwt({ sub: '1', role: 'ADMIN_GLOBAL', estabelecimento_id: 5, exp: futuro() - 1000 });
  const global = () => jwt({ sub: '1', role: 'ADMIN_GLOBAL', exp: futuro() });

  function comSessaoEscopada() {
    const token = escopado();
    localStorage.setItem('admin_token', token);
    localStorage.setItem('admin_refresh_token', 'refresh-velho');
    const ctx = montar();
    ctx.api.post.mockReturnValueOnce(of({ access_token: global(), refresh_token: 'refresh-novo', token_type: 'bearer' }));
    return { ...ctx, token };
  }

  it.each([400, 401, 403])('%s ao reaplicar a unidade encerra a sessão, sem travar a renovação', async (status) => {
    const { auth, api } = comSessaoEscopada();
    api.post.mockReturnValueOnce(erroHttp(status));
    const resultado = await Promise.race([
      auth.renovar(),
      new Promise((r) => setTimeout(() => r('TRAVOU'), 1000)),
    ]);
    expect(resultado).toBe('sessao_invalida');
    expect(auth.estaAutenticado()).toBe(false);
  });

  it.each([0, 500, 503])('falha de rede/servidor (%s) ao reaplicar mantém tokens e unidade anteriores', async (status) => {
    const { auth, api, token } = comSessaoEscopada();
    api.post.mockReturnValueOnce(erroHttp(status));
    expect(await auth.renovar()).toBe('sem_conexao');
    expect(auth.semConexao()).toBe(true);
    expect(auth.estaAutenticado()).toBe(true);
    expect(auth.usuario()?.estabelecimentoId).toBe(5);
    expect(auth.getToken()).toBe(token);
    expect(localStorage.getItem('admin_token')).toBe(token);
    expect(localStorage.getItem('admin_refresh_token')).toBe('refresh-velho');
  });

  it('nada é gravado antes de a reemissão do escopo dar certo', async () => {
    const { auth, api, token } = comSessaoEscopada();
    let gravadoDuranteAChamada: string | null = null;
    api.post.mockImplementationOnce(() => {
      gravadoDuranteAChamada = localStorage.getItem('admin_token');
      return erroHttp(0);
    });
    await auth.renovar();
    expect(gravadoDuranteAChamada).toBe(token);
  });
});

describe('AuthAdminService.logout', () => {
  it('apaga access e refresh token', () => {
    localStorage.setItem('admin_token', jwt({ sub: '1', role: 'MEDICO', exp: futuro() }));
    localStorage.setItem('admin_refresh_token', 'r');
    const { auth } = montar();
    auth.logout();
    expect(localStorage.getItem('admin_token')).toBeNull();
    expect(localStorage.getItem('admin_refresh_token')).toBeNull();
    expect(auth.estaAutenticado()).toBe(false);
  });
});
