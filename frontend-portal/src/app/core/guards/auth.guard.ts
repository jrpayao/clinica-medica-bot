import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from '../services/auth.service';

/** Só deixa passar com token no prazo (ou renovável); senão manda para o login. */
export const authGuard: CanActivateFn = async () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  if (auth.sessaoValida() || (await auth.renovar())) return true;
  // Sem conexão a sessão continua guardada: a tela abre e as chamadas tentam renovar de novo
  if (auth.semConexao() && !!auth.getToken()) return true;
  return router.createUrlTree(['/auth']);
};
