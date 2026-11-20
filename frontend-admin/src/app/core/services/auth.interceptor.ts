import { HttpErrorResponse, HttpInterceptorFn, HttpRequest } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, from, switchMap, throwError } from 'rxjs';
import { AuthAdminService } from './auth-admin.service';
import { SEM_INTERCEPTOR_DE_SESSAO } from './http-context';

const comToken = (req: HttpRequest<unknown>, token: string) =>
  req.clone({ setHeaders: { Authorization: `Bearer ${token}` } });

/**
 * Anexa o token. Em 401 renova a sessão uma vez (chamadas simultâneas compartilham o refresh) e repete.
 * Refresh recusado encerra a sessão e leva ao login; falha de rede mantém a sessão e só propaga o erro.
 */
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthAdminService);
  const router = inject(Router);
  const token = auth.getToken();

  if (!token || req.context.get(SEM_INTERCEPTOR_DE_SESSAO)) return next(req);

  // Login e refresh nunca disparam renovação (evita laço)
  const ehAuth = req.url.includes('/auth/');

  return next(comToken(req, token)).pipe(
    catchError((err: unknown) => {
      if (ehAuth || !(err instanceof HttpErrorResponse) || err.status !== 401) {
        return throwError(() => err);
      }

      // Outra requisição já renovou enquanto esta estava em voo: basta repetir com o token atual
      const atual = auth.getToken();
      if (atual && atual !== token) return next(comToken(req, atual));

      return from(auth.renovar()).pipe(
        switchMap((resultado) => {
          if (resultado === 'ok') return next(comToken(req, auth.getToken()!));
          if (resultado === 'sessao_invalida') {
            auth.logout();
            void router.navigate(['/login'], { queryParams: { expirada: 1 } });
          }
          return throwError(() => err);
        }),
      );
    }),
  );
};
