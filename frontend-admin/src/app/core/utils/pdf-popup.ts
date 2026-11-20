/** Efeitos de navegador usados para abrir PDF, separados para poderem ser trocados nos testes. */
export interface EntradaSaidaPdf {
  abrirJanela(): Window | null;
  criarUrl(arquivo: Blob): string;
  revogarUrl(url: string): void;
  baixar(url: string, nomeArquivo: string): void;
  agendar(acao: () => void, ms: number): void;
}

const NAVEGADOR: EntradaSaidaPdf = {
  abrirJanela: () => window.open('', '_blank'),
  criarUrl: (arquivo) => URL.createObjectURL(arquivo),
  revogarUrl: (url) => URL.revokeObjectURL(url),
  baixar: (url, nomeArquivo) => {
    const link = document.createElement('a');
    link.href = url;
    link.download = nomeArquivo;
    link.rel = 'noopener';
    document.body.appendChild(link);
    link.click();
    link.remove();
  },
  agendar: (acao, ms) => void setTimeout(acao, ms),
};

/** Janela já aberta (ou bloqueada) à espera do PDF. */
export interface AberturaDePdf {
  /** Aponta a janela para o PDF (ou baixa o arquivo, se o popup foi bloqueado). Em erro, fecha a janela. */
  concluir(obter: () => Promise<Blob>, nomeArquivo?: string): Promise<void>;
  /** Desiste (ex.: a emissão do documento falhou): fecha a janela em branco. */
  cancelar(): void;
}

/**
 * Abre a janela do PDF. Deve ser chamada de forma SÍNCRONA dentro do clique do usuário, antes de qualquer
 * `await`: abrir depois de esperar a rede perde o gesto do usuário e Safari/Firefox bloqueiam o popup.
 */
export function iniciarAberturaDePdf(io: EntradaSaidaPdf = NAVEGADOR): AberturaDePdf {
  const janela = io.abrirJanela();
  if (janela) janela.opener = null;

  return {
    cancelar: () => janela?.close(),
    async concluir(obter, nomeArquivo = 'documento.pdf') {
      let arquivo: Blob;
      try {
        arquivo = await obter();
      } catch (erro) {
        janela?.close();
        throw erro;
      }
      const url = io.criarUrl(arquivo);
      if (janela) janela.location.href = url;
      else io.baixar(url, nomeArquivo); // popup bloqueado: baixa em vez de perder o documento
      io.agendar(() => io.revogarUrl(url), 60_000);
    },
  };
}

/** Abre um PDF protegido (baixado com o token) em nova aba. Chamar direto do clique, sem `await` antes. */
export function abrirPdfEmNovaAba(
  obter: () => Promise<Blob>,
  io: EntradaSaidaPdf = NAVEGADOR,
  nomeArquivo = 'documento.pdf',
): Promise<void> {
  return iniciarAberturaDePdf(io).concluir(obter, nomeArquivo);
}
