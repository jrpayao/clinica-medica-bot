import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { AuthService } from '../../core/services/auth.service';

@Component({
  selector: 'app-auth',
  standalone: true,
  imports: [FormsModule],
  templateUrl: './auth.component.html',
  styleUrls: ['./auth.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AuthComponent {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  // Login do paciente: CPF + código enviado por WhatsApp
  readonly etapa = signal<'cpf' | 'codigo'>('cpf');
  readonly cpf = signal('');
  readonly codigo = signal('');

  readonly carregando = signal(false);
  readonly erro = signal('');

  // ── CPF helpers ──────────────────────────────────────────────────────────
  get cpfNumerosOnly(): string {
    return this.cpf().replace(/\D/g, '');
  }

  onCpfInput(event: Event): void {
    this.formatarCpf((event.target as HTMLInputElement).value);
  }

  onCodigoInput(event: Event): void {
    this.codigo.set((event.target as HTMLInputElement).value.replace(/\D/g, '').slice(0, 6));
  }

  formatarCpf(valor: string): void {
    const nums = valor.replace(/\D/g, '').slice(0, 11);
    let fmt = nums;
    if (nums.length > 9) fmt = `${nums.slice(0, 3)}.${nums.slice(3, 6)}.${nums.slice(6, 9)}-${nums.slice(9)}`;
    else if (nums.length > 6) fmt = `${nums.slice(0, 3)}.${nums.slice(3, 6)}.${nums.slice(6)}`;
    else if (nums.length > 3) fmt = `${nums.slice(0, 3)}.${nums.slice(3)}`;
    this.cpf.set(fmt);
  }

  // ── Solicitar o código (enviado por WhatsApp) ─────────────────────────────
  async solicitarSms(): Promise<void> {
    this.carregando.set(true);
    this.erro.set('');
    try {
      await this.auth.solicitarSms(this.cpfNumerosOnly);
      this.etapa.set('codigo');
    } catch (e: unknown) {
      this.erro.set(this.mensagemDoLimite(e) ?? 'Não foi possível pedir o código agora. Aguarde alguns minutos e tente novamente.');
    } finally {
      this.carregando.set(false);
    }
  }

  async verificarCodigo(): Promise<void> {
    this.carregando.set(true);
    this.erro.set('');
    try {
      await this.auth.verificarSms(this.cpfNumerosOnly, this.codigo());
      await this.router.navigate(['/chat']);
    } catch (e: unknown) {
      this.erro.set(this.mensagemDoLimite(e) ?? 'Código inválido ou expirado. Tente novamente.');
    } finally {
      this.carregando.set(false);
    }
  }

  /** Excesso de tentativas (429): o backend explica quanto esperar. */
  private mensagemDoLimite(e: unknown): string | null {
    const err = e as { status?: number; error?: { detail?: unknown } };
    return err?.status === 429 && typeof err.error?.detail === 'string' ? err.error.detail : null;
  }
}
