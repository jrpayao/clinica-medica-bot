import { describe, it, expect } from 'vitest';
import { formatarMensagemHtml } from './formatar-mensagem';

describe('formatarMensagemHtml', () => {
  it('escapa HTML vindo do assistente (XSS)', () => {
    const html = formatarMensagemHtml('<img src=x onerror=alert(1)>');
    expect(html).not.toContain('<img');
    expect(html).toContain('&lt;img src=x onerror=alert(1)&gt;');
  });

  it('escapa aspas, apóstrofos e &', () => {
    expect(formatarMensagemHtml(`a & "b" 'c'`)).toBe('a &amp; &quot;b&quot; &#39;c&#39;');
  });

  it('mantém negrito, bullets e quebras de linha', () => {
    const html = formatarMensagemHtml('**Olá**\n- item um\n* item dois');
    expect(html).toBe('<strong>Olá</strong><br>• item um<br>• item dois');
  });

  it('não deixa o negrito reabrir tags escapadas', () => {
    const html = formatarMensagemHtml('**<script>alert(1)</script>**');
    expect(html).toBe('<strong>&lt;script&gt;alert(1)&lt;/script&gt;</strong>');
  });
});
