import { Injectable, inject, signal, computed } from '@angular/core';
import { ApiService } from './api.service';
import { firstValueFrom } from 'rxjs';
import { config } from '../config/app-config';

interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

interface SmsResponse {
  mensagem: string;
  ttl_segundos: number;
}

/** Lê o `exp` (segundos) do JWT sem validar assinatura: serve só para não usar token vencido. */
function expiraEm(token: string): number | null {
  try {
    const corpo = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
    const exp = JSON.parse(atob(corpo)).exp;
    return typeof exp === 'number' ? exp : null;
  } catch {
    return null;
  }
}

export function tokenExpirado(token: string, folgaSegundos = 5): boolean {
  const exp = expiraEm(token);
  return exp === null || exp * 1000 <= Date.now() + folgaSegundos * 1000;
}

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly api = inject(ApiService);
  private renovando: Promise<boolean> | null = null;

  private readonly _token = signal<string | null>(
    typeof localStorage !== 'undefined' ? localStorage.getItem('access_token') : null
  );

  readonly estaAutenticado = computed(() => !!this._token());
  /** A última renovação falhou por rede ou servidor: os tokens foram mantidos e a próxima chamada tenta de novo. */
  readonly semConexao = signal(false);

  async solicitarSms(cpf: string): Promise<SmsResponse> {
    return firstValueFrom(
      this.api.post<SmsResponse>('/auth/sms/request', {
        cpf,
        estabelecimento_id: config.estabelecimentoId,
      })
    );
  }

  async verificarSms(cpf: string, codigo: string): Promise<void> {
    const res = await firstValueFrom(
      this.api.post<TokenResponse>('/auth/sms/verify', {
        cpf,
        codigo,
        estabelecimento_id: config.estabelecimentoId,
      })
    );
    this._salvarTokens(res);
  }

  getToken(): string | null {
    return this._token();
  }

  /** Há access token e ele ainda não venceu. */
  sessaoValida(): boolean {
    const token = this._token();
    return !!token && !tokenExpirado(token);
  }

  /** Troca o par de tokens pelo refresh token. Chamadas simultâneas compartilham um único pedido. */
  renovar(): Promise<boolean> {
    this.renovando ??= this._renovar().finally(() => (this.renovando = null));
    return this.renovando;
  }

  private async _renovar(): Promise<boolean> {
    const refresh = typeof localStorage !== 'undefined' ? localStorage.getItem('refresh_token') : null;
    if (!refresh) {
      this.semConexao.set(false);
      this.logout();
      return false;
    }
    try {
      const res = await firstValueFrom(
        this.api.post<TokenResponse>('/auth/refresh', { refresh_token: refresh })
      );
      this._salvarTokens(res);
      this.semConexao.set(false);
      return true;
    } catch (erro) {
      // Só o servidor dizendo que o refresh não vale encerra a sessão. Rede caída ou 5xx não pode
      // deslogar: entrar de novo custa um código por WhatsApp, limitado a 3 pedidos por 15 minutos.
      const status = (erro as { status?: number } | null)?.status;
      if (status === 400 || status === 401 || status === 403) {
        this.semConexao.set(false);
        this.logout();
      } else {
        this.semConexao.set(true);
      }
      return false;
    }
  }

  logout(): void {
    this.semConexao.set(false);
    this._token.set(null);
    if (typeof localStorage !== 'undefined') {
      localStorage.removeItem('access_token');
      localStorage.removeItem('refresh_token');
    }
  }

  private _salvarTokens(res: TokenResponse): void {
    this._token.set(res.access_token);
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem('access_token', res.access_token);
      localStorage.setItem('refresh_token', res.refresh_token);
    }
  }
}
