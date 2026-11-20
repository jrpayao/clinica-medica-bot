import { inject } from '@angular/core';
import { CanActivateChildFn, Router } from '@angular/router';
import { AuthAdminService } from '../services/auth-admin.service';
import { rotaInicial, rotaInicialDoModo, rotaPermitida } from '../services/perfil';

/** Impede que um perfil abra, pela URL, uma tela fora do seu menu. */
export const perfilGuard: CanActivateChildFn = (_rota, estado) => {
  const auth = inject(AuthAdminService);
  const router = inject(Router);
  const role = auth.usuario()?.role;
  if (!role) return router.createUrlTree(['/login']);
  if (rotaPermitida(role, estado.url)) return true;
  const destino = rotaInicialDoModo(role, auth.estabelecimentoAtivoId());
  // evita laço quando nem a rota inicial do perfil é permitida
  return router.createUrlTree([rotaPermitida(role, destino) ? destino : rotaInicial(role)]);
};
