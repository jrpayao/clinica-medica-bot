import { HttpErrorResponse, HttpInterceptorFn, HttpRequest } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, from, switchMap, throwError } from 'rxjs';
import { AuthService } from '../services/auth.service';

const comToken = (req: HttpRequest<unknown>, token: string) =>
  req.clone({ setHeaders: { Authorization: `Bearer ${token}` } });

/** Anexa o token; em 401 renova uma vez e repete. Sem renovação, encerra a sessão. */
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  const token = auth.getToken();

  if (!token) return next(req);

  // Login/refresh nunca disparam renovação (evita laço)
  const ehAuth = req.url.includes('/auth/');

  return next(comToken(req, token)).pipe(
    catchError((err: unknown) => {
      if (ehAuth || !(err instanceof HttpErrorResponse) || err.status !== 401) {
        return throwError(() => err);
      }
      return from(auth.renovar()).pipe(
        switchMap((renovou) => {
          if (renovou) return next(comToken(req, auth.getToken()!));
          // Sem rede ou servidor fora: mantém a sessão; a próxima chamada tenta renovar de novo
          if (auth.semConexao()) return throwError(() => err);
          auth.logout();
          // O chat aceita visitante: segue sem credencial. O resto volta ao login.
          if (req.url.includes('/chat/')) return next(req);
          void router.navigateByUrl('/auth');
          return throwError(() => err);
        })
      );
    })
  );
};
