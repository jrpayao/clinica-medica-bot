import { describe, expect, it } from 'vitest';
import { decodificarJwt, jwtExpirado } from './jwt';

/** Monta um JWT (sem assinatura válida) com o payload codificado em base64url, como o backend faz. */
function jwtCom(payload: object): string {
  const b64url = (s: string) =>
    btoa(String.fromCharCode(...new TextEncoder().encode(s)))
      .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  return `${b64url('{"alg":"HS256"}')}.${b64url(JSON.stringify(payload))}.assinatura`;
}

describe('decodificarJwt', () => {
  it('decodifica payload base64url com os caracteres - e _', () => {
    // '>>>???' vira '+' e '/' em base64 comum, e '-' e '_' em base64url
    const payload = { sub: '7', nome: '>>>???~~~ação', role: 'ADMIN_ESTABELECIMENTO' };
    const token = jwtCom(payload);
    expect(token.split('.')[1]).toMatch(/[-_]/);
    expect(decodificarJwt(token)).toEqual(payload);
  });

  it('decodifica payload cujo comprimento exige padding', () => {
    expect(decodificarJwt(jwtCom({ a: 1 }))).toEqual({ a: 1 });
    expect(decodificarJwt(jwtCom({ ab: 12 }))).toEqual({ ab: 12 });
  });

  it('devolve null para token malformado, em vez de inventar um payload', () => {
    expect(decodificarJwt('')).toBeNull();
    expect(decodificarJwt('abc')).toBeNull();
    expect(decodificarJwt('a.@@@.c')).toBeNull();
    expect(decodificarJwt(`a.${btoa('nao-json')}.c`)).toBeNull();
  });
});

describe('jwtExpirado', () => {
  const agora = Math.floor(Date.now() / 1000);

  it('token com exp no futuro não está expirado', () => {
    expect(jwtExpirado(jwtCom({ exp: agora + 600 }))).toBe(false);
  });

  it('token com exp no passado está expirado', () => {
    expect(jwtExpirado(jwtCom({ exp: agora - 1 }))).toBe(true);
  });

  it('respeita a folga: perto de vencer já conta como expirado', () => {
    expect(jwtExpirado(jwtCom({ exp: agora + 3 }), 10)).toBe(true);
  });

  it('token ilegível ou sem exp conta como expirado', () => {
    expect(jwtExpirado('lixo')).toBe(true);
    expect(jwtExpirado(jwtCom({ sub: '1' }))).toBe(true);
  });
});
