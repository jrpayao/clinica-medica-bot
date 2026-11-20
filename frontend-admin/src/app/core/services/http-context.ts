import { HttpContextToken } from '@angular/common/http';

/**
 * Marca uma chamada que o authInterceptor não deve tocar: sem token anexado e sem renovação em 401.
 * Usada na reemissão de escopo durante o refresh, que leva o próprio Authorization e nunca pode esperar por si mesma.
 */
export const SEM_INTERCEPTOR_DE_SESSAO = new HttpContextToken<boolean>(() => false);
