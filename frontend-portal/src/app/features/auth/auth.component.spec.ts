import { describe, it, expect, vi } from 'vitest';

describe('AuthComponent', () => {
  it('should be importable', async () => {
    const { AuthComponent } = await import('./auth.component');
    expect(AuthComponent).toBeDefined();
  });
});

describe('AuthService', () => {
  it('should be importable', async () => {
    const { AuthService } = await import('../../core/services/auth.service');
    expect(AuthService).toBeDefined();
  });

  it('should have required methods', async () => {
    const { AuthService } = await import('../../core/services/auth.service');
    expect(AuthService.prototype.solicitarSms).toBeDefined();
    expect(AuthService.prototype.verificarSms).toBeDefined();
    expect(AuthService.prototype.getToken).toBeDefined();
    expect(AuthService.prototype.logout).toBeDefined();
  });
});

describe('AuthService contrato do login por WhatsApp', () => {
  async function criar() {
    const { Injector } = await import('@angular/core');
    const { AuthService } = await import('../../core/services/auth.service');
    const { ApiService } = await import('../../core/services/api.service');
    const { environment } = await import('../../environments/environment');
    const { of } = await import('rxjs');
    const post = vi.fn().mockReturnValue(of({ access_token: 'a', refresh_token: 'r', token_type: 'bearer' }));
    const injector = Injector.create({
      providers: [
        { provide: ApiService, useValue: { post } },
        { provide: AuthService, useClass: AuthService, deps: [] },
      ],
    });
    return { auth: injector.get(AuthService), post, environment };
  }

  it('envia o estabelecimento ao pedir o código', async () => {
    const { auth, post, environment } = await criar();
    await auth.solicitarSms('12345678901');
    expect(post).toHaveBeenCalledWith('/auth/sms/request', {
      cpf: '12345678901',
      estabelecimento_id: environment.estabelecimentoId,
    });
  });

  it('envia o estabelecimento ao verificar o código', async () => {
    const { auth, post, environment } = await criar();
    await auth.verificarSms('12345678901', '123456');
    expect(post).toHaveBeenCalledWith('/auth/sms/verify', {
      cpf: '12345678901',
      codigo: '123456',
      estabelecimento_id: environment.estabelecimentoId,
    });
  });
});
