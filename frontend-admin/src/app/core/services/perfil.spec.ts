import { describe, expect, it } from 'vitest';
import { rotaInicial, rotaInicialDoModo, rotaPermitida, rotuloPerfil } from './perfil';

describe('rotuloPerfil', () => {
  it.each([
    ['ADMIN_GLOBAL', 'Administrador da plataforma'],
    ['ADMIN_ESTABELECIMENTO', 'Gestor da unidade'],
    ['RECEPCIONISTA', 'Recepção'],
    ['MEDICO', 'Profissional'],
  ])('%s → %s', (role, rotulo) => {
    expect(rotuloPerfil(role)).toBe(rotulo);
  });

  it('não expõe o identificador interno de um perfil desconhecido', () => {
    expect(rotuloPerfil('OUTRO_PERFIL')).toBe('Usuário');
    expect(rotuloPerfil(undefined)).toBe('');
  });
});

describe('rotaPermitida — RECEPCIONISTA', () => {
  it.each(['/recepcao', '/fila-espera', '/agenda', '/atendimentos', '/clientes', '/profissionais'])(
    'acessa %s',
    (rota) => expect(rotaPermitida('RECEPCIONISTA', rota)).toBe(true),
  );

  it.each([
    '/dashboard', '/relatorios', '/receituario', '/billing', '/billing/config', '/usuarios', '/minha-licenca', '/auditoria',
    '/vocabulario', '/catalogo', '/convenios', '/documentos', '/especialidades',
    '/estabelecimentos', '/licencas', '/platform-dashboard',
  ])('não acessa %s', (rota) => expect(rotaPermitida('RECEPCIONISTA', rota)).toBe(false));

  it('ignora query string e subcaminho', () => {
    expect(rotaPermitida('RECEPCIONISTA', '/atendimentos?data=2026-11-19&status=AGENDADA')).toBe(true);
    expect(rotaPermitida('RECEPCIONISTA', '/billing/config?x=1')).toBe(false);
  });
});

describe('rotaPermitida — ADMIN_ESTABELECIMENTO', () => {
  it.each([
    '/dashboard', '/recepcao', '/fila-espera', '/relatorios', '/usuarios', '/agenda', '/atendimentos', '/clientes',
    '/profissionais', '/especialidades', '/convenios', '/catalogo', '/vocabulario', '/receituario', '/billing',
    '/billing/config', '/documentos', '/minha-licenca',
  ])('acessa %s', (rota) => expect(rotaPermitida('ADMIN_ESTABELECIMENTO', rota)).toBe(true));

  it.each(['/estabelecimentos', '/licencas', '/auditoria', '/platform-dashboard', '/meu-dia', '/atender/3', '/meus-pacientes'])(
    'não acessa %s pela URL',
    (rota) => expect(rotaPermitida('ADMIN_ESTABELECIMENTO', rota)).toBe(false),
  );
});

describe('rotaPermitida — ADMIN_GLOBAL', () => {
  it.each([
    '/platform-dashboard', '/estabelecimentos', '/licencas', '/usuarios', '/billing', '/auditoria', '/dashboard',
    '/agenda', '/clientes', '/convenios', '/receituario',
  ])('acessa %s', (rota) => expect(rotaPermitida('ADMIN_GLOBAL', rota)).toBe(true));

  it.each(['/meu-dia', '/atender/3', '/meus-pacientes'])('não acessa a tela de profissional %s', (rota) =>
    expect(rotaPermitida('ADMIN_GLOBAL', rota)).toBe(false),
  );
});

describe('rotaPermitida — sem perfil reconhecido', () => {
  it.each([undefined, null, '', 'ADMIN', 'OUTRO'])('nega tudo para %s', (role) => {
    expect(rotaPermitida(role, '/dashboard')).toBe(false);
    expect(rotaPermitida(role, '/estabelecimentos')).toBe(false);
  });

  it('rota desconhecida é negada mesmo para administradores', () => {
    expect(rotaPermitida('ADMIN_GLOBAL', '/qualquer-coisa')).toBe(false);
  });
});

describe('rota de passagem /recarregar', () => {
  it.each(['ADMIN_GLOBAL', 'ADMIN_ESTABELECIMENTO', 'RECEPCIONISTA', 'MEDICO'])('liberada para %s', (role) =>
    expect(rotaPermitida(role, '/recarregar')).toBe(true),
  );
  it('negada sem perfil', () => expect(rotaPermitida(undefined, '/recarregar')).toBe(false));
});

describe('rotaInicialDoModo', () => {
  it('ADMIN_GLOBAL sem unidade ativa volta ao painel da plataforma', () => {
    expect(rotaInicialDoModo('ADMIN_GLOBAL', null)).toBe('/platform-dashboard');
  });

  it('ADMIN_GLOBAL dentro de uma unidade volta ao dashboard da unidade', () => {
    expect(rotaInicialDoModo('ADMIN_GLOBAL', 5)).toBe('/dashboard');
  });

  it('os demais perfis seguem a rota inicial do perfil', () => {
    expect(rotaInicialDoModo('MEDICO', 5)).toBe('/meu-dia');
    expect(rotaInicialDoModo('RECEPCIONISTA', 5)).toBe('/recepcao');
  });
});

describe('rotaPermitida — MEDICO', () => {
  it.each(['/meu-dia', '/atender/42', '/agenda', '/meus-pacientes'])('acessa %s', (rota) =>
    expect(rotaPermitida('MEDICO', rota)).toBe(true),
  );

  it.each([
    '/recepcao', '/fila-espera', '/relatorios', '/clientes', '/atendimentos', '/profissionais', '/dashboard',
    '/billing', '/usuarios',
  ])(
    'não acessa %s',
    (rota) => expect(rotaPermitida('MEDICO', rota)).toBe(false),
  );
});

describe('rotaInicial', () => {
  it('profissional cai no próprio dia', () => {
    expect(rotaInicial('MEDICO')).toBe('/meu-dia');
  });

  it('recepcionista cai no painel da recepção', () => {
    expect(rotaInicial('RECEPCIONISTA')).toBe('/recepcao');
  });

  it('administradores caem no dashboard', () => {
    expect(rotaInicial('ADMIN_ESTABELECIMENTO')).toBe('/dashboard');
    expect(rotaInicial('ADMIN_GLOBAL')).toBe('/dashboard');
  });
});
