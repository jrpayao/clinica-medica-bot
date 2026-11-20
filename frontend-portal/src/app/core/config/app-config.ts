import { environment } from '../../environments/environment';

/** Configuração resolvida em tempo de execução: o mesmo build serve qualquer unidade/ambiente. */
export interface AppConfig {
  apiUrl: string;
  wsUrl: string;
  estabelecimentoId: number;
  /** Hosts (com porta, se houver) autorizados a hospedar a sala de vídeo da teleconsulta. */
  jitsiHosts: string[];
}

export const config: AppConfig = {
  apiUrl: environment.apiUrl,
  wsUrl: environment.wsUrl,
  estabelecimentoId: environment.estabelecimentoId,
  jitsiHosts: [...environment.jitsiHosts],
};

/** URL relativa (`/v1/chat/ws`) vira ws(s):// da origem da página; absoluta fica como está. */
export function resolverWsUrl(url: string, local: { protocol: string; host: string }): string {
  if (/^wss?:\/\//i.test(url)) return url;
  const esquema = local.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${esquema}//${local.host}${url.startsWith('/') ? '' : '/'}${url}`;
}

export function wsBaseUrl(): string {
  return resolverWsUrl(config.wsUrl, typeof location !== 'undefined' ? location : { protocol: 'http:', host: 'localhost' });
}

/** Lê `/config.json` (publicado ao lado do app) e sobrescreve só os campos válidos. */
export async function carregarConfig(): Promise<void> {
  try {
    const resposta = await fetch('/config.json', { cache: 'no-store' });
    if (!resposta.ok) return;
    const dados = (await resposta.json()) as Record<string, unknown>;
    if (typeof dados['apiUrl'] === 'string' && dados['apiUrl']) config.apiUrl = dados['apiUrl'];
    if (typeof dados['wsUrl'] === 'string' && dados['wsUrl']) config.wsUrl = dados['wsUrl'];
    if (typeof dados['estabelecimentoId'] === 'number' && Number.isInteger(dados['estabelecimentoId'])) {
      config.estabelecimentoId = dados['estabelecimentoId'];
    }
    const hosts = dados['jitsiHosts'];
    if (Array.isArray(hosts) && hosts.length && hosts.every((h) => typeof h === 'string' && h)) {
      config.jitsiHosts = hosts as string[];
    }
  } catch {
    // sem config.json (ou ilegível): vale o environment
  }
}
