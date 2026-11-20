import { describe, expect, it } from 'vitest';
import { blocosDoTermo, deveAcompanhar, intervaloMs, mensagemDeErro, salaConfiavel } from './teleconsulta.model';

describe('deveAcompanhar', () => {
  it('acompanha enquanto a situação ainda pode mudar', () => {
    expect(deveAcompanhar('CEDO')).toBe(true);
    expect(deveAcompanhar('SALA_DE_ESPERA')).toBe(true);
    expect(deveAcompanhar('EM_ANDAMENTO')).toBe(true);
  });

  it('para quando depende do paciente ou já terminou', () => {
    expect(deveAcompanhar('AGUARDANDO_CONSENTIMENTO')).toBe(false);
    expect(deveAcompanhar('ENCERRADA')).toBe(false);
    expect(deveAcompanhar('CANCELADA')).toBe(false);
  });
});

describe('intervaloMs', () => {
  it('consulta devagar quando ainda é cedo e rápido na sala de espera', () => {
    expect(intervaloMs('CEDO')).toBe(30_000);
    expect(intervaloMs('SALA_DE_ESPERA')).toBe(5_000);
    expect(intervaloMs('EM_ANDAMENTO')).toBe(5_000);
  });
});

describe('blocosDoTermo', () => {
  it('separa a introdução dos itens numerados', () => {
    const termo = 'Atendimento por vídeo.\n\nVocê declara que:\n1. Concorda.\n2. Está em local reservado.';
    expect(blocosDoTermo(termo)).toEqual({
      paragrafos: ['Atendimento por vídeo.', 'Você declara que:'],
      itens: ['Concorda.', 'Está em local reservado.'],
    });
  });
});

describe('salaConfiavel', () => {
  it('aceita https do host configurado', () => {
    expect(salaConfiavel('https://meet.jit.si/sala-abc?jwt=x', ['meet.jit.si'])).toBe(true);
  });

  it('aceita host com porta quando listado com porta', () => {
    expect(salaConfiavel('https://localhost:8443/sala', ['localhost:8443'])).toBe(true);
    expect(salaConfiavel('https://localhost:9999/sala', ['localhost:8443'])).toBe(false);
  });

  it('rejeita outro host, javascript:, http e lixo', () => {
    expect(salaConfiavel('https://evil.example/x', ['meet.jit.si'])).toBe(false);
    expect(salaConfiavel('https://meet.jit.si.evil.example/x', ['meet.jit.si'])).toBe(false);
    expect(salaConfiavel('javascript:alert(1)', ['meet.jit.si'])).toBe(false);
    expect(salaConfiavel('http://meet.jit.si/x', ['meet.jit.si'])).toBe(false);
    expect(salaConfiavel('não é url', ['meet.jit.si'])).toBe(false);
    expect(salaConfiavel(null, ['meet.jit.si'])).toBe(false);
  });
});

describe('mensagemDeErro', () => {
  it('status 0 ou 5xx é falha de conexão que deve repetir', () => {
    expect(mensagemDeErro({ status: 0 })).toEqual({ tipo: 'rede', repetir: true });
    expect(mensagemDeErro({ status: 503 })).toEqual({ tipo: 'rede', repetir: true });
  });

  it('404 é link inválido; 4xx é recusa sem repetir', () => {
    expect(mensagemDeErro({ status: 404 })).toEqual({ tipo: 'invalido', repetir: false });
    expect(mensagemDeErro({ status: 409 })).toEqual({ tipo: 'recusado', repetir: false });
    expect(mensagemDeErro({ status: 422 })).toEqual({ tipo: 'recusado', repetir: false });
  });
});
