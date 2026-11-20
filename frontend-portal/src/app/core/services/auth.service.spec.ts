import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Injector } from '@angular/core';
import { of, throwError } from 'rxjs';
import { AuthService } from './auth.service';
import { ApiService } from './api.service';

function jwt(expSegundos: number): string {
  const b64 = (o: object) => btoa(JSON.stringify(o)).replace(/=/g, '').replace(/\+/g, '-').replace(/\//g, '_');
  return `${b64({ alg: 'HS256' })}.${b64({ exp: expSegundos })}.sig`;
}
const agora = () => Math.floor(Date.now() / 1000);

function criar(post: ReturnType<typeof vi.fn>) {
  const injector = Injector.create({
    providers: [
      { provide: ApiService, useValue: { post } },
      { provide: AuthService, useClass: AuthService, deps: [] },
    ],
  });
  return injector.get(AuthService);
}

describe('AuthService — sessão', () => {
  beforeEach(() => localStorage.clear());

  it('sessaoValida é falso sem token e com token expirado', () => {
    expect(criar(vi.fn()).sessaoValida()).toBe(false);
    localStorage.setItem('access_token', jwt(agora() - 10));
    expect(criar(vi.fn()).sessaoValida()).toBe(false);
  });

  it('sessaoValida é verdadeiro com token no prazo', () => {
    localStorage.setItem('access_token', jwt(agora() + 600));
    expect(criar(vi.fn()).sessaoValida()).toBe(true);
  });

  it('renovar troca o par de tokens usando o refresh token guardado', async () => {
    localStorage.setItem('access_token', jwt(agora() - 10));
    localStorage.setItem('refresh_token', 'refresh-velho');
    const novo = jwt(agora() + 600);
    const post = vi.fn().mockReturnValue(of({ access_token: novo, refresh_token: 'refresh-novo', token_type: 'bearer' }));
    const auth = criar(post);

    expect(await auth.renovar()).toBe(true);
    expect(post).toHaveBeenCalledWith('/auth/refresh', { refresh_token: 'refresh-velho' });
    expect(auth.getToken()).toBe(novo);
    expect(localStorage.getItem('refresh_token')).toBe('refresh-novo');
  });

  it('renovar em chamadas simultâneas faz um único POST', async () => {
    localStorage.setItem('refresh_token', 'r');
    const post = vi.fn().mockReturnValue(of({ access_token: jwt(agora() + 60), refresh_token: 'r2', token_type: 'bearer' }));
    const auth = criar(post);
    await Promise.all([auth.renovar(), auth.renovar()]);
    expect(post).toHaveBeenCalledTimes(1);
  });

  it('renovar falho limpa os tokens', async () => {
    localStorage.setItem('access_token', 'a');
    localStorage.setItem('refresh_token', 'r');
    const auth = criar(vi.fn().mockReturnValue(throwError(() => ({ status: 401 }))));
    expect(await auth.renovar()).toBe(false);
    expect(auth.getToken()).toBeNull();
    expect(localStorage.getItem('refresh_token')).toBeNull();
  });

  it.each([400, 401, 403])('renovar recusado com %i encerra a sessão', async (status) => {
    localStorage.setItem('access_token', 'a');
    localStorage.setItem('refresh_token', 'r');
    const auth = criar(vi.fn().mockReturnValue(throwError(() => ({ status }))));
    expect(await auth.renovar()).toBe(false);
    expect(auth.semConexao()).toBe(false);
    expect(localStorage.getItem('refresh_token')).toBeNull();
  });

  it.each([0, 500, 502, 503])('renovar com falha de rede/servidor (%i) mantém os tokens e sinaliza sem conexão', async (status) => {
    localStorage.setItem('access_token', 'a');
    localStorage.setItem('refresh_token', 'r');
    const auth = criar(vi.fn().mockReturnValue(throwError(() => ({ status }))));
    expect(await auth.renovar()).toBe(false);
    expect(auth.semConexao()).toBe(true);
    expect(auth.getToken()).toBe('a');
    expect(localStorage.getItem('refresh_token')).toBe('r');
  });

  it('a próxima renovação tenta de novo e limpa o estado sem conexão', async () => {
    localStorage.setItem('refresh_token', 'r');
    const novo = jwt(agora() + 600);
    const post = vi.fn()
      .mockReturnValueOnce(throwError(() => ({ status: 0 })))
      .mockReturnValueOnce(of({ access_token: novo, refresh_token: 'r2', token_type: 'bearer' }));
    const auth = criar(post);
    expect(await auth.renovar()).toBe(false);
    expect(auth.semConexao()).toBe(true);
    expect(await auth.renovar()).toBe(true);
    expect(auth.semConexao()).toBe(false);
  });

  it('logout e renovar sem refresh token zeram semConexao', async () => {
    localStorage.setItem('refresh_token', 'r');
    const auth = criar(vi.fn().mockReturnValue(throwError(() => ({ status: 0 }))));
    await auth.renovar();
    expect(auth.semConexao()).toBe(true);
    auth.logout();
    expect(auth.semConexao()).toBe(false);

    localStorage.setItem('refresh_token', 'r');
    const auth2 = criar(vi.fn().mockReturnValue(throwError(() => ({ status: 0 }))));
    await auth2.renovar();
    localStorage.removeItem('refresh_token');
    expect(await auth2.renovar()).toBe(false);
    expect(auth2.semConexao()).toBe(false);
  });

  it('renovar sem refresh token falha sem chamar a API', async () => {
    const post = vi.fn();
    expect(await criar(post).renovar()).toBe(false);
    expect(post).not.toHaveBeenCalled();
  });
});
