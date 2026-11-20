import { describe, it, expect, vi, afterEach } from 'vitest';
import { config, carregarConfig, resolverWsUrl } from './app-config';

describe('app-config', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('resolverWsUrl mantém URL absoluta', () => {
    expect(resolverWsUrl('wss://api.exemplo.com/v1/chat/ws', { protocol: 'https:', host: 'x.com' })).toBe(
      'wss://api.exemplo.com/v1/chat/ws'
    );
  });

  it('resolverWsUrl deriva wss:// da origem quando a URL é relativa', () => {
    expect(resolverWsUrl('/v1/chat/ws', { protocol: 'https:', host: 'portal.exemplo.com' })).toBe(
      'wss://portal.exemplo.com/v1/chat/ws'
    );
    expect(resolverWsUrl('/v1/chat/ws', { protocol: 'http:', host: 'localhost:4200' })).toBe(
      'ws://localhost:4200/v1/chat/ws'
    );
  });

  it('carregarConfig mescla o config.json sobre o environment', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ estabelecimentoId: 7, jitsiHosts: ['video.clinica.com'], lixo: 1 }),
    }));
    await carregarConfig();
    expect(config.estabelecimentoId).toBe(7);
    expect(config.jitsiHosts).toEqual(['video.clinica.com']);
    expect((config as any).lixo).toBeUndefined();
  });

  it('carregarConfig ignora falha de rede e valores de tipo errado', async () => {
    const antes = config.estabelecimentoId;
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
    await carregarConfig();
    expect(config.estabelecimentoId).toBe(antes);
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ estabelecimentoId: 'x' }) }));
    await carregarConfig();
    expect(config.estabelecimentoId).toBe(antes);
  });
});
