import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { Injector } from '@angular/core';
import { ApiService } from './api.service';
import { ChatService, atrasoReconexaoMs, ESTABILIDADE_MS } from './chat.service';

class FakeWebSocket {
  static OPEN = 1;
  static instancias: FakeWebSocket[] = [];
  readyState = 0;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: ((e?: unknown) => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public url: string) {
    FakeWebSocket.instancias.push(this);
  }
  send(d: string) { this.sent.push(d); }
  close() { this.readyState = 3; this.onclose?.(); }
  abrir() { this.readyState = 1; this.onopen?.(); }
  cair() { this.readyState = 3; this.onclose?.(); }
  receber(texto: string) { this.onmessage?.({ data: texto }); }
}

function criar(): ChatService {
  return Injector.create({
    providers: [
      { provide: ApiService, useValue: { post: vi.fn() } },
      { provide: ChatService, useClass: ChatService, deps: [] },
    ],
  }).get(ChatService);
}

describe('ChatService — conexão', () => {
  beforeEach(() => {
    FakeWebSocket.instancias = [];
    vi.useFakeTimers();
    vi.stubGlobal('WebSocket', FakeWebSocket);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('ao cair a conexão zera digitando e confirmando', () => {
    const svc = criar();
    svc.conectar('tok');
    FakeWebSocket.instancias[0].abrir();
    svc.digitando.set(true);
    svc.confirmando.set(true);

    FakeWebSocket.instancias[0].cair();

    expect(svc.conectado()).toBe(false);
    expect(svc.digitando()).toBe(false);
    expect(svc.confirmando()).toBe(false);
  });

  it('reconecta sozinho na mesma sessão, com espera crescente', () => {
    const svc = criar();
    svc.conectar('tok-abc');
    FakeWebSocket.instancias[0].abrir();
    FakeWebSocket.instancias[0].cair();
    expect(svc.reconectando()).toBe(true);

    vi.advanceTimersByTime(atrasoReconexaoMs(0));
    expect(FakeWebSocket.instancias).toHaveLength(2);
    expect(FakeWebSocket.instancias[1].url.endsWith('/tok-abc')).toBe(true);

    FakeWebSocket.instancias[1].cair();
    vi.advanceTimersByTime(atrasoReconexaoMs(0));
    expect(FakeWebSocket.instancias).toHaveLength(2);
    vi.advanceTimersByTime(atrasoReconexaoMs(1));
    expect(FakeWebSocket.instancias).toHaveLength(3);
    expect(atrasoReconexaoMs(1)).toBeGreaterThan(atrasoReconexaoMs(0));
  });

  it('depois de várias tentativas desiste e marca conexaoPerdida; reconectarManual retoma', () => {
    const svc = criar();
    svc.conectar('tok');
    for (let i = 0; i < 20; i++) {
      FakeWebSocket.instancias[FakeWebSocket.instancias.length - 1].cair();
      vi.advanceTimersByTime(60_000);
    }
    expect(svc.conexaoPerdida()).toBe(true);
    expect(svc.reconectando()).toBe(false);
    const total = FakeWebSocket.instancias.length;

    svc.reconectarManual();
    expect(FakeWebSocket.instancias).toHaveLength(total + 1);
    expect(FakeWebSocket.instancias[total].url.endsWith('/tok')).toBe(true);
    FakeWebSocket.instancias[total].abrir();
    expect(svc.conectado()).toBe(true);
    expect(svc.conexaoPerdida()).toBe(false);
  });

  it('conectar com sucesso zera as tentativas', () => {
    const svc = criar();
    svc.conectar('tok');
    FakeWebSocket.instancias[0].cair();
    vi.advanceTimersByTime(atrasoReconexaoMs(0));
    FakeWebSocket.instancias[1].abrir();
    expect(svc.reconectando()).toBe(false);
    vi.advanceTimersByTime(ESTABILIDADE_MS); // ficou aberta: a conexão é considerada boa
    FakeWebSocket.instancias[1].cair();
    const antes = FakeWebSocket.instancias.length;
    vi.advanceTimersByTime(atrasoReconexaoMs(0));
    expect(FakeWebSocket.instancias).toHaveLength(antes + 1);
  });

  it('servidor que aceita e fecha na hora (1011) não gera laço de 1 s: o atraso cresce até desistir', () => {
    const svc = criar();
    svc.conectar('tok');
    const atrasos: number[] = [];
    for (let i = 0; i < 20 && !svc.conexaoPerdida(); i++) {
      const ws = FakeWebSocket.instancias[FakeWebSocket.instancias.length - 1];
      ws.abrir();
      ws.cair();
      const antes = FakeWebSocket.instancias.length;
      let ms = 0;
      while (FakeWebSocket.instancias.length === antes && !svc.conexaoPerdida() && ms < 60_000) {
        vi.advanceTimersByTime(500);
        ms += 500;
      }
      atrasos.push(ms);
    }
    expect(svc.conexaoPerdida()).toBe(true);
    expect(atrasos.length).toBeLessThanOrEqual(7);
    expect(atrasos[3]).toBeGreaterThan(atrasos[0]);
  });

  it('uma mensagem do servidor já prova que a conexão é boa e zera as tentativas', () => {
    const svc = criar();
    svc.conectar('tok');
    FakeWebSocket.instancias[0].cair();
    vi.advanceTimersByTime(atrasoReconexaoMs(0));
    FakeWebSocket.instancias[1].abrir();
    FakeWebSocket.instancias[1].receber(JSON.stringify({ resposta: 'oi' }));
    FakeWebSocket.instancias[1].cair();
    const antes = FakeWebSocket.instancias.length;
    vi.advanceTimersByTime(atrasoReconexaoMs(0));
    expect(FakeWebSocket.instancias).toHaveLength(antes + 1);
  });

  it('sessão expirada não reconecta e pede nova conversa', () => {
    const svc = criar();
    svc.conectar('tok');
    FakeWebSocket.instancias[0].abrir();
    FakeWebSocket.instancias[0].receber(JSON.stringify({ resposta: 'expirou', sessao_expirada: true }));
    FakeWebSocket.instancias[0].cair();
    vi.advanceTimersByTime(120_000);
    expect(FakeWebSocket.instancias).toHaveLength(1);
    expect(svc.sessaoExpirada()).toBe(true);
    expect(svc.reconectando()).toBe(false);
  });

  it('JSON inválido do servidor não derruba o serviço', () => {
    const svc = criar();
    svc.conectar('tok');
    FakeWebSocket.instancias[0].abrir();
    svc.digitando.set(true);
    expect(() => FakeWebSocket.instancias[0].receber('{não é json')).not.toThrow();
    expect(svc.digitando()).toBe(false);
  });

  it('emergência continua marcada depois de uma queda', () => {
    const svc = criar();
    svc.conectar('tok');
    FakeWebSocket.instancias[0].abrir();
    FakeWebSocket.instancias[0].receber(JSON.stringify({ resposta: 'SAMU 192', emergencia: true }));
    FakeWebSocket.instancias[0].cair();
    expect(svc.emergencia()).toBe(true);
  });

  it('desconectar limpa tudo e cancela a reconexão', () => {
    const svc = criar();
    svc.conectar('tok');
    FakeWebSocket.instancias[0].abrir();
    svc.slotsSugeridos.set([{ id: 1, data: 'd', hora_inicio: 'a', hora_fim: 'b', profissional_nome: 'x' }]);
    svc.teleconsultaLink.set('https://x');
    svc.digitando.set(true);
    svc.confirmando.set(true);

    svc.desconectar();

    expect(svc.slotsSugeridos()).toEqual([]);
    expect(svc.teleconsultaLink()).toBeNull();
    expect(svc.digitando()).toBe(false);
    expect(svc.confirmando()).toBe(false);
    expect(svc.reconectando()).toBe(false);
    vi.advanceTimersByTime(120_000);
    expect(FakeWebSocket.instancias).toHaveLength(1);
  });

  it('enviar só funciona com a conexão aberta', () => {
    const svc = criar();
    svc.conectar('tok');
    svc.enviar('oi');
    expect(svc.mensagens()).toHaveLength(0);
    FakeWebSocket.instancias[0].abrir();
    svc.enviar('oi');
    expect(svc.mensagens()).toHaveLength(1);
    expect(FakeWebSocket.instancias[0].sent[0]).toBe(JSON.stringify({ mensagem: 'oi' }));
  });
});
