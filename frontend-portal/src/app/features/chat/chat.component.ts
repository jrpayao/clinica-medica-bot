import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  OnDestroy,
  OnInit,
  afterNextRender,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DatePipe } from '@angular/common';
import { ChatService, Convenio } from '../../core/services/chat.service';
import { formatarMensagemHtml } from '../../core/util/formatar-mensagem';

/** Mesmo limite do backend (T167): mensagens maiores são recusadas. */
export const MAX_CARACTERES = 1000;

@Component({
  selector: 'app-chat',
  standalone: true,
  imports: [FormsModule, DatePipe],
  templateUrl: './chat.component.html',
  styleUrls: ['./chat.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ChatComponent implements OnInit, OnDestroy {
  readonly chat = inject(ChatService);
  private readonly injector = inject(Injector);
  readonly maxCaracteres = MAX_CARACTERES;
  readonly inputMensagem = signal('');
  readonly erroSessao = signal('');

  private readonly messagesContainer = viewChild<ElementRef<HTMLDivElement>>('messagesContainer');

  constructor() {
    // Rola para o fim sempre que chega mensagem ou o indicador de digitação muda
    effect(() => {
      this.chat.mensagens();
      this.chat.digitando();
      afterNextRender(() => this._scrollToBottom(), { injector: this.injector });
    });
  }

  ngOnInit(): void {
    void this.iniciar();
  }

  ngOnDestroy(): void {
    this.chat.desconectar();
  }

  /** Abre uma sessão de chat e conecta; falhas (inclusive recusas do backend) viram aviso na tela. */
  async iniciar(): Promise<void> {
    this.erroSessao.set('');
    try {
      const token = await this.chat.criarSessao();
      this.chat.conectar(token);
    } catch (err: unknown) {
      const detail = (err as { error?: { detail?: unknown } })?.error?.detail;
      this.erroSessao.set(typeof detail === 'string' ? detail : 'Erro ao iniciar sessão de chat.');
    }
  }

  /** Reabre a conexão da mesma conversa. */
  reconectar(): void {
    this.chat.reconectarManual();
  }

  /** Descarta a conversa atual (expirada) e começa outra. */
  async novaConversa(): Promise<void> {
    this.chat.desconectar();
    await this.iniciar();
  }

  private _scrollToBottom(): void {
    const el = this.messagesContainer()?.nativeElement;
    if (el) el.scrollTop = el.scrollHeight;
  }

  enviar(): void {
    const msg = this.inputMensagem().trim();
    if (!msg || msg.length > MAX_CARACTERES) return;
    this.chat.enviar(msg);
    this.inputMensagem.set('');
  }

  selecionarConvenio(conv: Convenio): void {
    this.chat.convenios.set([]);
    this.chat.enviarQuickReply(`Sim, meu convênio é ${conv.nome}`);
  }

  /** HTML já escapado; o Angular ainda o sanitiza ao ligar em [innerHTML]. */
  formatarMensagem(texto: string): string {
    return formatarMensagemHtml(texto);
  }
}
