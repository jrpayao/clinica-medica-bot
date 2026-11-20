const ESCAPES: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
};

/**
 * Texto do assistente -> HTML seguro. Escapa tudo primeiro; só depois aplica
 * negrito, bullets e quebras de linha, que são as únicas tags que sobram.
 */
export function formatarMensagemHtml(texto: string): string {
  return texto
    .replace(/[&<>"']/g, (c) => ESCAPES[c])
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/^[*-] (.+)$/gm, '• $1')
    .replace(/\n/g, '<br>');
}
