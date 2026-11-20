/**
 * Decodifica o payload de um JWT (base64url) sem validar a assinatura.
 * Serve só para a interface saber quem é o usuário e quando o token vence;
 * quem decide o que é permitido é sempre o backend.
 */
export function decodificarJwt(token: string): Record<string, unknown> | null {
  try {
    const segmento = token.split('.')[1];
    if (!segmento) return null;
    const base64 = segmento.replace(/-/g, '+').replace(/_/g, '/');
    const preenchido = base64 + '='.repeat((4 - (base64.length % 4)) % 4);
    const binario = atob(preenchido);
    const texto = new TextDecoder().decode(Uint8Array.from(binario, (c) => c.charCodeAt(0)));
    const payload = JSON.parse(texto);
    return payload && typeof payload === 'object' && !Array.isArray(payload) ? payload : null;
  } catch {
    return null;
  }
}

/** Token ilegível ou sem `exp` conta como expirado. `folgaSegundos` antecipa o vencimento. */
export function jwtExpirado(token: string, folgaSegundos = 0): boolean {
  const exp = decodificarJwt(token)?.['exp'];
  return typeof exp !== 'number' || exp * 1000 <= Date.now() + folgaSegundos * 1000;
}
