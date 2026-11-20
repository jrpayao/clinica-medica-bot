import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Injector, runInInjectionContext } from '@angular/core';
import { DomSanitizer } from '@angular/platform-browser';
import { of } from 'rxjs';
import { ApiService } from '../../core/services/api.service';
import { ToastService } from '../../core/services/toast.service';
import { ReceituarioComponent } from './receituario.component';
import { PapelTimbrado } from './receituario.model';

const salvo: PapelTimbrado = { tem_logo: false, marca_dagua: true, rodape: 'Rodapé salvo', atualizado_em: null };

function montar() {
  const api = {
    get: vi.fn(() => of(salvo)),
    post: vi.fn(() => of({ ...salvo, tem_logo: true })),
    delete: vi.fn(() => of({})),
    getBlob: vi.fn(() => of(new Blob(['x']))),
  };
  const injector = Injector.create({
    providers: [
      { provide: ApiService, useValue: api },
      { provide: ToastService, useValue: { sucesso: vi.fn(), erro: vi.fn() } },
      { provide: DomSanitizer, useValue: { bypassSecurityTrustUrl: (u: string) => u } },
    ],
  });
  const c = runInInjectionContext(injector, () => new ReceituarioComponent());
  return { api, c };
}

const eventoComArquivo = () =>
  ({ target: { files: [new File(['png'], 'logo.png', { type: 'image/png' })], value: 'logo.png' } }) as unknown as Event;

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => 'blob:logo');
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => vi.restoreAllMocks());

describe('ReceituarioComponent — edições não salvas', () => {
  it('enviar o logo não descarta o rodapé e a marca-d\'água ainda não salvos', async () => {
    const { c } = montar();
    await c.ngOnInit();
    c.rodape.set('Rodapé novo, ainda não salvo');
    c.marcaDagua.set(false);

    await c.escolherArquivo(eventoComArquivo());

    expect(c.config()?.tem_logo).toBe(true);
    expect(c.rodape()).toBe('Rodapé novo, ainda não salvo');
    expect(c.marcaDagua()).toBe(false);
    expect(c.alterado()).toBe(true);
  });

  it('remover o logo também preserva as edições pendentes', async () => {
    const { c, api } = montar();
    api.get.mockReturnValue(of({ ...salvo, tem_logo: true }));
    await c.ngOnInit();
    c.rodape.set('Outro rodapé');

    await c.removerLogo();

    expect(c.config()?.tem_logo).toBe(false);
    expect(c.rodape()).toBe('Outro rodapé');
  });

  it('o carregamento inicial continua preenchendo o formulário com o que está salvo', async () => {
    const { c } = montar();
    await c.ngOnInit();
    expect(c.rodape()).toBe('Rodapé salvo');
    expect(c.marcaDagua()).toBe(true);
  });
});
