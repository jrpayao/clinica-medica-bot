import { describe, expect, it, vi } from 'vitest';
import { abrirPdfEmNovaAba, EntradaSaidaPdf } from './pdf-popup';

function montar(opts: { bloqueado?: boolean } = {}) {
  const ordem: string[] = [];
  const janela = { location: { href: '' }, opener: {} as unknown, close: vi.fn(() => ordem.push('close')) };
  const io: EntradaSaidaPdf = {
    abrirJanela: vi.fn(() => { ordem.push('abrir'); return opts.bloqueado ? null : (janela as unknown as Window); }),
    criarUrl: vi.fn(() => 'blob:abc'),
    revogarUrl: vi.fn(),
    baixar: vi.fn(() => { ordem.push('baixar'); }),
    agendar: vi.fn(),
  };
  return { io, janela, ordem };
}

describe('abrirPdfEmNovaAba', () => {
  it('abre a janela antes de esperar o arquivo (evita bloqueio de popup) e depois aponta para o PDF', async () => {
    const { io, janela, ordem } = montar();
    const obter = vi.fn(async () => { ordem.push('obter'); return new Blob(['x']); });
    await abrirPdfEmNovaAba(obter, io);
    expect(ordem).toEqual(['abrir', 'obter']);
    expect(janela.location.href).toBe('blob:abc');
    expect(janela.opener).toBeNull();
    expect(io.agendar).toHaveBeenCalledTimes(1);
  });

  it('se o download do arquivo falha, fecha a janela em branco e propaga o erro', async () => {
    const { io, janela } = montar();
    await expect(abrirPdfEmNovaAba(async () => { throw new Error('falhou'); }, io)).rejects.toThrow('falhou');
    expect(janela.close).toHaveBeenCalled();
  });

  it('popup bloqueado: baixa o arquivo por link em vez de perder o documento', async () => {
    const { io } = montar({ bloqueado: true });
    await abrirPdfEmNovaAba(async () => new Blob(['x']), io, 'receita.pdf');
    expect(io.baixar).toHaveBeenCalledWith('blob:abc', 'receita.pdf');
  });
});
