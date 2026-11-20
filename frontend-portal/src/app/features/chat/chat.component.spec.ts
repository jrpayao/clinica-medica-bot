import { describe, it, expect, vi } from 'vitest';
import { Injector } from '@angular/core';
import { ChatService } from '../../core/services/chat.service';
import { ApiService } from '../../core/services/api.service';

// ============================================================
// T85 — Fluxo guiado: chips, cards, banner emergência
// T172 — XSS no texto do assistente, serviço sem ganchos de teste
// ============================================================

function criarServico(): ChatService {
  return Injector.create({
    providers: [
      { provide: ApiService, useValue: { post: vi.fn() } },
      { provide: ChatService, useClass: ChatService, deps: [] },
    ],
  }).get(ChatService);
}

describe('ChatComponent', () => {
  it('should be importable', async () => {
    const { ChatComponent } = await import('./chat.component');
    expect(ChatComponent).toBeDefined();
  });

  it('formatarMensagem escapa HTML do assistente (XSS)', async () => {
    const { ChatComponent } = await import('./chat.component');
    // formatarMensagem não depende de estado: usa o protótipo
    const html = ChatComponent.prototype.formatarMensagem('<img src=x onerror=alert(1)> **ok**');
    expect(html).not.toContain('<img');
    expect(html).toContain('&lt;img');
    expect(html).toContain('<strong>ok</strong>');
  });

  it('limita a mensagem ao mesmo tamanho do backend', async () => {
    const { MAX_CARACTERES } = await import('./chat.component');
    expect(MAX_CARACTERES).toBe(1000);
  });
});

describe('ChatService — lógica de processamento WebSocket', () => {
  it('não expõe ganchos de teste no código de produção', async () => {
    const mod = (await import('../../core/services/chat.service')) as Record<string, unknown>;
    expect(mod['createTestService']).toBeUndefined();
    expect('_enviarFn' in criarServico()).toBe(false);
  });

  it('emergencia=true seta emergencia', () => {
    const svc = criarServico();
    svc._processarMensagemWs({ emergencia: true, resposta: 'SAMU 192' });
    expect(svc.emergencia()).toBe(true);
  });

  it('sem emergencia mantém false', () => {
    const svc = criarServico();
    svc._processarMensagemWs({ resposta: 'Qual é o seu nome?', estado: 'COLETANDO_NOME' });
    expect(svc.emergencia()).toBe(false);
  });

  it('quick_replies popula quickReplies', () => {
    const svc = criarServico();
    svc._processarMensagemWs({
      resposta: 'Possui convênio?',
      estado: 'COLETANDO_CONVENIO',
      quick_replies: ['Sim, tenho convênio', 'Não, sou particular'],
    });
    expect(svc.quickReplies()).toContain('Não, sou particular');
    expect(svc.quickReplies()).toHaveLength(2);
  });

  it('estado atualiza o signal estado', () => {
    const svc = criarServico();
    svc._processarMensagemWs({ resposta: 'ok', estado: 'OUVINDO_SINTOMAS' });
    expect(svc.estado()).toBe('OUVINDO_SINTOMAS');
  });

  it('recusa por limite do backend aparece como mensagem do assistente', () => {
    const svc = criarServico();
    svc.digitando.set(true);
    svc._processarMensagemWs({ resposta: 'Limite de mensagens atingido.', limitado: true });
    expect(svc.digitando()).toBe(false);
    expect(svc.mensagens().at(-1)?.content).toBe('Limite de mensagens atingido.');
  });

  it('enviarQuickReply limpa quickReplies', () => {
    const svc = criarServico();
    svc.quickReplies.set(['Sim', 'Não']);
    svc.enviarQuickReply('Não'); // sem conexão: não envia, mas limpa os botões
    expect(svc.quickReplies()).toHaveLength(0);
  });
});
