import { Injectable, inject, signal, computed } from '@angular/core';
import { HttpContext, HttpErrorResponse } from '@angular/common/http';
import { ApiService } from './api.service';
import { firstValueFrom } from 'rxjs';
import { SEM_INTERCEPTOR_DE_SESSAO } from './http-context';
import { decodificarJwt, jwtExpirado } from '../utils/jwt';

/**
 * Resultado de uma tentativa de renovar a sessão:
 *  - ok: novo par de tokens guardado;
 *  - sessao_invalida: o servidor recusou o refresh token (400/401) e a sessão foi encerrada;
 *  - sem_conexao: rede ou servidor indisponíveis (status 0/5xx) — a sessão é mantida para tentar de novo.
 */
export type ResultadoRenovacao = 'ok' | 'sessao_invalida' | 'sem_conexao';

interface TokensResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface AdminUser {
  id: number;
  nome: string;
  email: string;
  role: 'RECEPCIONISTA' | 'MEDICO' | 'ADMIN_GLOBAL' | 'ADMIN_ESTABELECIMENTO';
  estabelecimentoId: number | null;
}

@Injectable({ providedIn: 'root' })
export class AuthAdminService {
  private readonly api = inject(ApiService);
  private readonly TOKEN_KEY      = 'admin_token';
  private readonly REFRESH_KEY    = 'admin_refresh_token';
  private readonly SUPERADMIN_KEY = 'admin_superadmin_mode';
  private readonly FILTRO_EST_KEY = 'admin_filtro_est_id';

  private readonly _token = signal<string | null>(
    typeof localStorage !== 'undefined' ? localStorage.getItem(this.TOKEN_KEY) : null
  );
  readonly estaAutenticado = signal(this._token() !== null);
  readonly usuario = signal<AdminUser | null>(null);
  /** true quando a última renovação da sessão falhou por rede/servidor (a sessão continua válida) */
  readonly semConexao = signal(false);
  private renovando: Promise<ResultadoRenovacao> | null = null;

  /** Flag: ADMIN_GLOBAL optou por não selecionar estabelecimento (modo super admin) */
  private readonly _modoSuperAdmin = signal(
    typeof sessionStorage !== 'undefined'
      ? sessionStorage.getItem(this.SUPERADMIN_KEY) === '1'
      : false
  );
  readonly modoSuperAdmin = this._modoSuperAdmin.asReadonly();

  /**
   * Filtro global de estabelecimento para ADMIN_GLOBAL em modo global.
   * Persiste durante a sessão via sessionStorage.
   * JWT scoped (estabelecimentoId no usuario) tem prioridade sobre este valor.
   */
  private readonly _estabelecimentoFiltroId = signal<number | null>(
    typeof sessionStorage !== 'undefined'
      ? (() => {
          const v = sessionStorage.getItem('admin_filtro_est_id');
          return v ? parseInt(v, 10) : null;
        })()
      : null
  );

  /**
   * ID do estabelecimento ativo:
   *   1. JWT com est_id (scoped token ou ADMIN_ESTABELECIMENTO)
   *   2. Filtro global selecionado no toolbar (ADMIN_GLOBAL modo global)
   *   3. null → nenhum estabelecimento selecionado
   */
  readonly estabelecimentoAtivoId = computed<number | null>(
    () => this.usuario()?.estabelecimentoId ?? this._estabelecimentoFiltroId() ?? null
  );

  /** ADMIN_GLOBAL sem estabelecimento ativo (nem JWT nem filtro global) */
  readonly semEstabelecimento = computed(
    () => this.usuario()?.role === 'ADMIN_GLOBAL' && this.estabelecimentoAtivoId() === null
  );

  /** ADMIN_GLOBAL sem estabelecimento e sem ter optado pelo modo super admin → forçar seleção */
  readonly precisaSelecionarEstabelecimento = computed(() => {
    const u = this.usuario();
    return u?.role === 'ADMIN_GLOBAL'
      && u?.estabelecimentoId === null
      && !this._modoSuperAdmin();
  });

  constructor() {
    // Restaurar usuário do token persistido no localStorage
    const token = this._token();
    if (token && !this._aplicarToken(token, null)) {
      this.logout();
    }
  }

  async login(email: string, senha: string): Promise<void> {
    const res = await firstValueFrom(
      this.api.post<TokensResponse>('/auth/login', { email, senha })
    );
    if (!this._aplicarToken(res.access_token, email)) {
      this.logout();
      throw new Error('Token de acesso inválido.');
    }
    this._guardarTokens(res.access_token, res.refresh_token);
    this.estaAutenticado.set(true);
  }

  /**
   * Troca o par de tokens pelo refresh token. Chamadas simultâneas compartilham um único pedido.
   * Só encerra a sessão quando o servidor recusa o refresh token (400/401); falha de rede mantém a sessão.
   */
  renovar(): Promise<ResultadoRenovacao> {
    this.renovando ??= this._renovar().finally(() => (this.renovando = null));
    return this.renovando;
  }

  /**
   * Refresh + reemissão do escopo são um passo só: nada é gravado até os dois darem certo.
   *  - 400/401/403 em qualquer um: sessão encerrada (expirou);
   *  - rede/5xx: mantém tokens e unidade anteriores e sinaliza sem conexão; a próxima chamada tenta de novo.
   */
  private async _renovar(): Promise<ResultadoRenovacao> {
    const refresh = localStorage.getItem(this.REFRESH_KEY);
    if (!refresh) {
      this.logout();
      return 'sessao_invalida';
    }
    const anterior = this.usuario();
    try {
      const res = await firstValueFrom(
        this.api.post<TokensResponse>('/auth/refresh', { refresh_token: refresh })
      );
      let access = res.access_token;
      const rota = this._rotaDeEscopo(anterior, decodificarJwt(access));
      if (rota) {
        // O token novo ainda não foi gravado: vai explícito no cabeçalho e fora do interceptor,
        // que não pode tentar renovar a sessão enquanto esta mesma renovação está pendente.
        const escopado = await firstValueFrom(
          this.api.post<{ access_token: string }>(
            rota,
            { estabelecimento_id: anterior!.estabelecimentoId },
            {
              headers: { Authorization: `Bearer ${access}` },
              context: new HttpContext().set(SEM_INTERCEPTOR_DE_SESSAO, true),
            }
          )
        );
        access = escopado.access_token;
      }
      if (!this._aplicarToken(access, null)) {
        this.logout();
        return 'sessao_invalida';
      }
      this._guardarTokens(access, res.refresh_token);
      this.semConexao.set(false);
      return 'ok';
    } catch (e) {
      if (e instanceof HttpErrorResponse && [400, 401, 403].includes(e.status)) {
        this.logout();
        return 'sessao_invalida';
      }
      this.semConexao.set(true);
      return 'sem_conexao';
    }
  }

  /**
   * O refresh token foi emitido no login e não conhece a unidade escolhida depois (ADMIN_GLOBAL em
   * uma clínica, profissional em outra unidade): o access token novo volta sem ela.
   * Devolve a rota que reemite o escopo anterior, ou null se não for preciso.
   */
  private _rotaDeEscopo(anterior: AdminUser | null, novo: Record<string, unknown> | null): string | null {
    const alvo = anterior?.estabelecimentoId ?? null;
    if (!anterior || alvo === null || (novo?.['estabelecimento_id'] ?? null) === alvo) return null;
    if (anterior.role === 'ADMIN_GLOBAL') return '/admin/selecionar-estabelecimento';
    if (anterior.role === 'MEDICO') return '/profissional/selecionar-unidade';
    return null;
  }

  /** Access token ausente, ilegível ou vencido (com 5 s de folga). */
  tokenExpirado(): boolean {
    const token = this._token();
    return !token || jwtExpirado(token, 5);
  }

  async selecionarEstabelecimento(estabelecimentoId: number): Promise<void> {
    const res = await firstValueFrom(
      this.api.post<{ access_token: string; token_type: string; estabelecimento_id: number }>(
        '/admin/selecionar-estabelecimento',
        { estabelecimento_id: estabelecimentoId }
      )
    );
    this._trocarAccessToken(res.access_token);
    // JWT agora tem est_id — limpar filtro global (redundante)
    this._limparFiltroGlobal();
  }

  /** Unidades onde o profissional logado atende. */
  async unidadesDoProfissional(): Promise<Array<{ id: number; nome: string }>> {
    try {
      return await firstValueFrom(
        this.api.get<Array<{ id: number; nome: string }>>('/profissional/unidades'),
      );
    } catch {
      return [];
    }
  }

  /** Profissional troca de unidade: novo token, restrito às unidades onde ele tem vínculo. */
  async selecionarUnidadeDoProfissional(estabelecimentoId: number): Promise<void> {
    const res = await firstValueFrom(
      this.api.post<{ access_token: string }>('/profissional/selecionar-unidade', {
        estabelecimento_id: estabelecimentoId,
      }),
    );
    this._trocarAccessToken(res.access_token);
  }

  /** ADMIN_GLOBAL seleciona estabelecimento via toolbar (modo global, sem trocar JWT). */
  selecionarFiltroGlobal(id: number | null): void {
    if (id !== null) {
      sessionStorage.setItem(this.FILTRO_EST_KEY, String(id));
    } else {
      sessionStorage.removeItem(this.FILTRO_EST_KEY);
    }
    this._estabelecimentoFiltroId.set(id);
  }

  /** ADMIN_GLOBAL volta ao modo global — emite novo token sem estabelecimento_id. */
  async voltarModoGlobal(): Promise<void> {
    const res = await firstValueFrom(
      this.api.post<{ access_token: string }>('/admin/modo-global', {})
    );
    this._trocarAccessToken(res.access_token);
    this._limparFiltroGlobal();
    sessionStorage.setItem(this.SUPERADMIN_KEY, '1');
    this._modoSuperAdmin.set(true);
  }

  logout(): void {
    localStorage.removeItem(this.TOKEN_KEY);
    localStorage.removeItem(this.REFRESH_KEY);
    sessionStorage.removeItem(this.SUPERADMIN_KEY);
    this._limparFiltroGlobal();
    this._token.set(null);
    this._modoSuperAdmin.set(false);
    this.estaAutenticado.set(false);
    this.usuario.set(null);
  }

  private _limparFiltroGlobal(): void {
    sessionStorage.removeItem(this.FILTRO_EST_KEY);
    this._estabelecimentoFiltroId.set(null);
  }

  getToken(): string | null {
    return this._token();
  }

  /** Guarda o par de tokens recebido no login/refresh. */
  private _guardarTokens(access: string, refresh: string): void {
    localStorage.setItem(this.TOKEN_KEY, access);
    localStorage.setItem(this.REFRESH_KEY, refresh);
    this._token.set(access);
  }

  /** Troca só o access token (token escopado para uma unidade); o refresh token continua o mesmo. */
  private _trocarAccessToken(access: string): void {
    if (!this._aplicarToken(access, null)) {
      this.logout();
      throw new Error('Token de acesso inválido.');
    }
    localStorage.setItem(this.TOKEN_KEY, access);
    this._token.set(access);
  }

  /** Lê o perfil do token. Token ilegível não vira "ADMIN": devolve false e quem chamou encerra a sessão. */
  private _aplicarToken(token: string, emailFallback: string | null): boolean {
    const payload = decodificarJwt(token);
    const role = payload?.['role'];
    if (!payload || typeof role !== 'string' || payload['sub'] == null) return false;
    const email = typeof payload['email'] === 'string' ? payload['email'] : null;
    this.usuario.set({
      id: Number(payload['sub']),
      nome: (payload['nome'] as string | undefined) ?? email?.split('@')[0] ?? 'Admin',
      email: email ?? emailFallback ?? '',
      role: role as AdminUser['role'],
      estabelecimentoId: (payload['estabelecimento_id'] as number | null | undefined) ?? null,
    });
    return true;
  }
}
