import { describe, expect, it, vi } from 'vitest';
import { Injector, runInInjectionContext, signal } from '@angular/core';
import { of } from 'rxjs';
import { FormBuilder } from '@angular/forms';
import { ApiService } from '../../core/services/api.service';
import { AuthAdminService } from '../../core/services/auth-admin.service';
import { ToastService } from '../../core/services/toast.service';
import { BillingConfigComponent } from './billing-config.component';

function montar(role: string) {
  const api = {
    get: vi.fn(() => of({ daily_limit_usd: 10, monthly_limit_usd: 200, alert_threshold: 0.8 })),
    patch: vi.fn(() => of({})),
  };
  const injector = Injector.create({
    providers: [
      FormBuilder,
      { provide: ApiService, useValue: api },
      { provide: ToastService, useValue: { sucesso: vi.fn(), erro: vi.fn() } },
      { provide: AuthAdminService, useValue: { usuario: signal({ role }) } },
    ],
  });
  return { api, c: runInInjectionContext(injector, () => new BillingConfigComponent()) };
}

describe('BillingConfigComponent — somente leitura para quem não é ADMIN_GLOBAL', () => {
  it('ADMIN_GLOBAL pode editar', async () => {
    const { c } = montar('ADMIN_GLOBAL');
    await c.ngOnInit();
    expect(c.podeEditar()).toBe(true);
    expect(c.form.enabled).toBe(true);
  });

  it('ADMIN_ESTABELECIMENTO vê os limites, mas o formulário fica desabilitado e não salva', async () => {
    const { c, api } = montar('ADMIN_ESTABELECIMENTO');
    await c.ngOnInit();
    expect(c.podeEditar()).toBe(false);
    expect(c.form.disabled).toBe(true);
    expect(c.form.getRawValue().daily_limit_usd).toBe(10);
    await c.salvar();
    expect(api.patch).not.toHaveBeenCalled();
  });
});
