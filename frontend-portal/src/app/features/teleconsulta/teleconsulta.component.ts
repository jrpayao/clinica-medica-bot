import {
  ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, inject, signal,
} from '@angular/core';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { ActivatedRoute } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { ApiService } from '../../core/services/api.service';
import { config } from '../../core/config/app-config';
import {
  ROTULO_DOCUMENTO, TeleconsultaPaciente, blocosDoTermo, deveAcompanhar, intervaloMs, mensagemDeErro, salaConfiavel,
} from './teleconsulta.model';

const TENTATIVAS_ACEITE = 3;
const ESPERA_ACEITE_MS = 2_000;

/** Teleconsulta do paciente: aceite do termo, sala de espera, chamada de vídeo e documentos. */
@Component({
  selector: 'app-teleconsulta',
  standalone: true,
  templateUrl: './teleconsulta.component.html',
  styleUrl: './teleconsulta.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class TeleconsultaComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly sanitizer = inject(DomSanitizer);
  private readonly destroyRef = inject(DestroyRef);
  private readonly token = inject(ActivatedRoute).snapshot.paramMap.get('token') ?? '';
  private readonly base = `/teleconsulta/${encodeURIComponent(this.token)}`;

  readonly dados = signal<TeleconsultaPaciente | null>(null);
  readonly carregando = signal(true);
  readonly linkInvalido = signal(false);
  readonly semConexao = signal(false);
  readonly aceito = signal(false);
  readonly enviando = signal(false);
  /** Mensagem quando o aceite do termo não passou (recusa do servidor ou rede esgotada) */
  readonly erroAceite = signal('');
  /** A sala informada pelo servidor não está num host autorizado: não é exibida */
  readonly salaBloqueada = signal(false);
  readonly salaLink = signal<string | null>(null);

  // A sala só é montada uma vez: recriar o quadro a cada consulta derrubaria a chamada
  readonly salaUrl = signal<SafeResourceUrl | null>(null);
  private salaAtual: string | null = null;

  readonly rotuloDocumento = ROTULO_DOCUMENTO;
  readonly termo = computed(() => {
    const t = this.dados()?.termo;
    return t ? blocosDoTermo(t.texto) : null;
  });

  private temporizador: ReturnType<typeof setTimeout> | null = null;

  ngOnInit(): void {
    this.destroyRef.onDestroy(() => this.temporizador && clearTimeout(this.temporizador));
    void this.atualizar(true);
  }

  urlDoDocumento(id: number): string {
    return `${config.apiUrl}${this.base}/documentos/${id}.pdf`;
  }

  async aceitar(): Promise<void> {
    if (!this.aceito() || this.enviando()) return;
    this.enviando.set(true);
    this.erroAceite.set('');
    try {
      for (let tentativa = 1; ; tentativa++) {
        try {
          this.aplicar(await firstValueFrom(this.api.post<TeleconsultaPaciente>(`${this.base}/consentimento`, {})));
          this.semConexao.set(false);
          return;
        } catch (e: unknown) {
          const erro = mensagemDeErro(e);
          if (erro.tipo === 'invalido') {
            this.linkInvalido.set(true);
            return;
          }
          if (!erro.repetir) {
            this.erroAceite.set('Não foi possível registrar o aceite agora. Atualize a página ou fale com a clínica.');
            return;
          }
          if (tentativa >= TENTATIVAS_ACEITE) {
            this.erroAceite.set('Sem conexão com o servidor. Confira sua internet e toque em "Aceitar e entrar" de novo.');
            return;
          }
          await new Promise((r) => setTimeout(r, ESPERA_ACEITE_MS * tentativa));
        }
      }
    } finally {
      this.enviando.set(false);
    }
  }

  /** Primeira carga só lê; depois do termo aceito, cada consulta também avisa que o paciente está na página. */
  private async atualizar(primeira = false): Promise<void> {
    try {
      const acompanha = !primeira && this.dados() && deveAcompanhar(this.dados()!.situacao);
      const resposta = acompanha
        ? await firstValueFrom(this.api.post<TeleconsultaPaciente>(`${this.base}/presenca`, {}))
        : await firstValueFrom(this.api.get<TeleconsultaPaciente>(this.base));
      this.semConexao.set(false);
      this.aplicar(resposta);
      // quem volta à página com o termo já aceito entra na sala de espera na hora
      if (primeira && deveAcompanhar(resposta.situacao)) this.agendar(0);
    } catch (e: unknown) {
      const erro = mensagemDeErro(e);
      if (erro.tipo === 'invalido') this.linkInvalido.set(true);
      else if (erro.repetir) {
        this.semConexao.set(true);
        this.agendar(10_000);
      } else {
        this.erroAceite.set('O servidor recusou o pedido. Atualize a página ou fale com a clínica.');
      }
    } finally {
      this.carregando.set(false);
    }
  }

  private aplicar(resposta: TeleconsultaPaciente): void {
    this.dados.set(resposta);
    if (resposta.sala_url !== this.salaAtual) {
      this.salaAtual = resposta.sala_url;
      // Só host autorizado vira src do quadro: o bypass abaixo não pode valer para qualquer URL
      const confiavel = salaConfiavel(resposta.sala_url, config.jitsiHosts);
      this.salaBloqueada.set(!!resposta.sala_url && !confiavel);
      this.salaLink.set(confiavel ? resposta.sala_url : null);
      this.salaUrl.set(confiavel ? this.sanitizer.bypassSecurityTrustResourceUrl(resposta.sala_url!) : null);
    }
    if (deveAcompanhar(resposta.situacao)) this.agendar(intervaloMs(resposta.situacao));
  }

  private agendar(ms: number): void {
    if (this.temporizador) clearTimeout(this.temporizador);
    this.temporizador = setTimeout(() => void this.atualizar(), ms);
  }
}
