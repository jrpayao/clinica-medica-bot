import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthAdminService } from '../services/auth-admin.service';

/** Exige sessão. Access token vencido é renovado aqui; refresh recusado volta ao login com aviso. */
export const authGuard: CanActivateFn = async () => {
  const auth = inject(AuthAdminService);
  const router = inject(Router);

  if (!auth.estaAutenticado()) {
    return router.createUrlTree(['/login']);
  }

  if (auth.tokenExpirado()) {
    const resultado = await auth.renovar();
    if (resultado === 'sessao_invalida') {
      return router.createUrlTree(['/login'], { queryParams: { expirada: 1 } });
    }
    // sem_conexao: mantém a sessão; as telas mostram o erro e o aviso de conexão do painel
  }

  return true;
};
