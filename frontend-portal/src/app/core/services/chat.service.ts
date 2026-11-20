import { Injectable, inject, signal } from '@angular/core';
import { ApiService } from './api.service';
import { config, wsBaseUrl } from '../config/app-config';
import { firstValueFrom } from 'rxjs';


export interface Mensagem {
  role: 'user' | 'assistant';
  content: string;
  timestamp: Date;
}

export interface SlotSugerido {
  id: number;
  data: string;
  hora_inicio: string;
  hora_fim: string;
  profissional_nome: string;
  aceita_online?: boolean;
}

export interface Convenio {
  id: number;
  nome: string;
}

export interface WsMensagem {
  resposta?: string;
  estado?: string;
  emergencia?: boolean;
  slots_sugeridos?: SlotSugerido[];
  quick_replies?: string[];
  convenios?: Convenio[];
  confirmacao?: { mensagem?: string };
  teleconsulta_link?: string | null;
  sessao_expirada?: boolean;
  /** Recusa por limite (mensagens/hora, tamanho, sessão ocupada) */
  limitado?: boolean;
}

const MAX_TENTATIVAS = 5;

/** Tempo que a conexão precisa ficar aberta para contar como boa e zerar as tentativas. */
export const ESTABILIDADE_MS = 10_000;

/** 1s, 2s, 4s, 8s, 15s (teto): reconexão automática com espera crescente. */
export function atrasoReconexaoMs(tentativa: number): number {
  return Math.min(1000 * 2 ** tentativa, 15_000);
}

@Injectable({ providedIn: 'root' })
export class ChatService {
  private readonly api = inject(ApiService);
  private ws: WebSocket | null = null;
  private tokenWs: string | null = null;
  private tentativas = 0;
  private temporizador: ReturnType<typeof setTimeout> | null = null;
  private temporizadorEstavel: ReturnType<typeof setTimeout> | null = null;
  private encerrando = false;

  // Sinais base
  readonly mensagens = signal<Mensagem[]>([]);
  readonly digitando = signal(false);
  readonly conectado = signal(false);
  readonly confirmando = signal(false);
  readonly sessionToken = signal<string | null>(null);
  /** Tentando reabrir a conexão sozinho (mesma sessão) */
  readonly reconectando = signal(false);
  /** Esgotou as tentativas automáticas: só o botão "Reconectar" retoma */
  readonly conexaoPerdida = signal(false);
  /** O servidor encerrou a sessão: só uma nova conversa resolve */
  readonly sessaoExpirada = signal(false);

  // Sinais do fluxo guiado (T85)
  readonly emergencia = signal(false);
  readonly quickReplies = signal<string[]>([]);
  readonly convenios = signal<Convenio[]>([]);
  readonly estado = signal<string>('START');
  readonly slotsSugeridos = signal<SlotSugerido[]>([]);
  /** Link da sala quando o agendamento confirmado foi online */
  readonly teleconsultaLink = signal<string | null>(null);

  async criarSessao(): Promise<string> {
    const res = await firstValueFrom(
      this.api.post<{ session_token: string }>('/chat/sessao', {
        canal: 'PORTAL',
        estabelecimento_id: config.estabelecimentoId,
      })
    );
    this.sessionToken.set(res.session_token);
    return res.session_token;
  }

  conectar(token: string): void {
    this._cancelarReconexao();
    this.tentativas = 0;
    this.conexaoPerdida.set(false);
    this.sessaoExpirada.set(false);
    this.tokenWs = token;
    this._abrir();
  }

  /** Nova tentativa a pedido do paciente, na mesma sessão (o histórico fica no servidor). */
  reconectarManual(): void {
    if (!this.tokenWs || this.sessaoExpirada()) return;
    this._cancelarReconexao();
    this.tentativas = 0;
    this.conexaoPerdida.set(false);
    this._abrir();
  }

  private _abrir(): void {
    const ws = new WebSocket(`${wsBaseUrl()}/${this.tokenWs}`);
    this.ws = ws;

    ws.onopen = () => {
      if (this.ws !== ws) return;
      // Não zera já: um servidor que aceita e fecha na hora (1011) giraria num laço de 1 s.
      // Só conta como boa a conexão que recebe algo do servidor ou fica aberta um tempo.
      this._cancelarEstabilidade();
      this.temporizadorEstavel = setTimeout(() => {
        this.temporizadorEstavel = null;
        if (this.ws === ws) this.tentativas = 0;
      }, ESTABILIDADE_MS);
      this.reconectando.set(false);
      this.conexaoPerdida.set(false);
      this.conectado.set(true);
    };
    ws.onmessage = (event) => {
      if (this.ws !== ws) return;
      this.tentativas = 0;
      try {
        this._processarMensagemWs(JSON.parse(event.data));
      } catch {
        this.digitando.set(false);
      }
    };
    ws.onclose = () => this._aoFechar(ws);
    ws.onerror = () => {
      // o navegador dispara onclose logo em seguida; ali se decide se reconecta
      if (this.ws === ws) this.conectado.set(false);
    };
  }

  private _aoFechar(ws: WebSocket): void {
    if (this.ws !== ws) return; // conexão antiga, já substituída ou encerrada
    this._cancelarEstabilidade();
    this.ws = null;
    this.conectado.set(false);
    this.digitando.set(false);
    this.confirmando.set(false);
    if (this.encerrando || this.sessaoExpirada()) return;

    if (this.tentativas >= MAX_TENTATIVAS) {
      this.reconectando.set(false);
      this.conexaoPerdida.set(true);
      return;
    }
    this.reconectando.set(true);
    this.temporizador = setTimeout(() => {
      this.temporizador = null;
      this.tentativas++;
      this._abrir();
    }, atrasoReconexaoMs(this.tentativas));
  }

  private _cancelarEstabilidade(): void {
    if (this.temporizadorEstavel) clearTimeout(this.temporizadorEstavel);
    this.temporizadorEstavel = null;
  }

  private _cancelarReconexao(): void {
    this._cancelarEstabilidade();
    if (this.temporizador) clearTimeout(this.temporizador);
    this.temporizador = null;
    this.reconectando.set(false);
  }

  _processarMensagemWs(data: WsMensagem): void {
    this.digitando.set(false);

    if (data.estado) {
      this.estado.set(data.estado);
    }

    if (data.emergencia) {
      this.emergencia.set(true);
    }

    // Quando há confirmação, ela já contém a mensagem completa — evitar duplicata
    if (data.resposta && !data.confirmacao) {
      this.mensagens.update((msgs) => [
        ...msgs,
        { role: 'assistant', content: data.resposta!, timestamp: new Date() },
      ]);
    }

    // Botões valem só para a pergunta atual: cada resposta do assistente substitui os anteriores
    this.quickReplies.set(data.quick_replies ?? []);
    this.convenios.set(data.convenios ?? []);

    if (data.slots_sugeridos) {
      this.slotsSugeridos.set(data.slots_sugeridos);
    }

    if (data.confirmacao) {
      this.confirmando.set(false);
      this.teleconsultaLink.set(data.teleconsulta_link ?? null);
      this.slotsSugeridos.set([]);
      this.mensagens.update((msgs) => [
        ...msgs,
        {
          role: 'assistant',
          content: data.confirmacao!.mensagem ?? 'Agendamento confirmado!',
          timestamp: new Date(),
        },
      ]);
    }

    if (data.sessao_expirada) {
      this.sessaoExpirada.set(true);
      this.conectado.set(false);
    }
  }

  enviar(mensagem: string): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;

    this.mensagens.update((msgs) => [
      ...msgs,
      { role: 'user', content: mensagem, timestamp: new Date() },
    ]);

    this.digitando.set(true);
    this.ws.send(JSON.stringify({ mensagem }));
  }

  enviarQuickReply(texto: string): void {
    this.quickReplies.set([]);
    this.enviar(texto);
  }

  confirmarSlot(slotId: number): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.confirmando.set(true);
    this.ws.send(JSON.stringify({ confirmar_slot_id: slotId }));
  }

  desconectar(): void {
    this.encerrando = true;
    this._cancelarReconexao();
    const ws = this.ws;
    this.ws = null;
    ws?.close();
    this.encerrando = false;
    this.tokenWs = null;
    this.tentativas = 0;
    this.conexaoPerdida.set(false);
    this.sessaoExpirada.set(false);
    this.digitando.set(false);
    this.confirmando.set(false);
    this.slotsSugeridos.set([]);
    this.teleconsultaLink.set(null);
    this.conectado.set(false);
    this.mensagens.set([]);
    this.sessionToken.set(null);
    this.emergencia.set(false);
    this.quickReplies.set([]);
    this.convenios.set([]);
    this.estado.set('START');
  }
}
