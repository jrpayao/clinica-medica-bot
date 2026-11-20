import { CanDeactivateFn } from '@angular/router';

/** Tela que guarda texto digitado ainda não enviado ao servidor (ex.: prontuário com salvamento adiado). */
export interface ComAlteracoesPendentes {
  temAlteracoesPendentes(): boolean;
  /** Tenta salvar agora; devolve true se não restou nada pendente. */
  salvarPendencias(): Promise<boolean>;
}

/**
 * Ao sair da tela, salva o que estiver pendente. Só se o salvamento falhar pergunta ao usuário
 * antes de descartar o que foi digitado.
 */
export const alteracoesPendentesGuard: CanDeactivateFn<ComAlteracoesPendentes> = async (
  tela,
  _rota,
  _estado,
  _proximo,
  confirmar: () => boolean = () =>
    window.confirm('Não foi possível salvar o registro do atendimento. Sair mesmo assim e perder o que foi digitado?'),
) => {
  if (!tela.temAlteracoesPendentes()) return true;
  if (await tela.salvarPendencias()) return true;
  return confirmar();
};
