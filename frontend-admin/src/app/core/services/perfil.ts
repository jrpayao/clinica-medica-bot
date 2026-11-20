/** Perfis de acesso do painel: rótulos para exibição e rotas liberadas por perfil. */

const ROTULOS: Record<string, string> = {
  ADMIN_GLOBAL: 'Administrador da plataforma',
  ADMIN_ESTABELECIMENTO: 'Gestor da unidade',
  ADMIN: 'Administrador',
  RECEPCIONISTA: 'Recepção',
  MEDICO: 'Profissional',
};

/** Telas de unidade comuns a quem administra uma clínica (ADMIN_ESTABELECIMENTO e ADMIN_GLOBAL dentro dela). */
const ROTAS_DA_UNIDADE = [
  '/dashboard', '/recepcao', '/fila-espera', '/relatorios', '/usuarios', '/agenda', '/atendimentos', '/clientes',
  '/profissionais', '/especialidades', '/convenios', '/catalogo', '/vocabulario', '/receituario', '/billing',
  '/documentos',
] as const;

/**
 * Rotas do painel liberadas por perfil (primeiro segmento da URL). Perfil ausente daqui não acessa nada:
 * o menu já esconde o resto, e esta lista impede abrir a tela digitando a URL.
 */
/** Rota de passagem (sem conteúdo) usada para recarregar a tela atual; liberada a todo perfil conhecido. */
const ROTAS_COMUNS = ['/recarregar'] as const;

const ROTAS_POR_PERFIL_BASE: Record<string, readonly string[]> = {
  ADMIN_GLOBAL: [
    ...ROTAS_DA_UNIDADE, '/platform-dashboard', '/estabelecimentos', '/licencas', '/auditoria',
  ],
  ADMIN_ESTABELECIMENTO: [...ROTAS_DA_UNIDADE, '/minha-licenca'],
  RECEPCIONISTA: ['/recepcao', '/fila-espera', '/agenda', '/atendimentos', '/clientes', '/profissionais'],
  MEDICO: ['/meu-dia', '/atender', '/agenda', '/meus-pacientes'],
};

const ROTAS_POR_PERFIL: Record<string, readonly string[]> = Object.fromEntries(
  Object.entries(ROTAS_POR_PERFIL_BASE).map(([perfil, rotas]) => [perfil, [...rotas, ...ROTAS_COMUNS]]),
);

const ROTA_INICIAL: Record<string, string> = {
  RECEPCIONISTA: '/recepcao',
  MEDICO: '/meu-dia',
};

export function rotuloPerfil(role: string | null | undefined): string {
  if (!role) return '';
  return ROTULOS[role] ?? 'Usuário';
}

/** Primeiro segmento da URL, sem query string: '/billing/config?x=1' → '/billing'. */
function segmentoPrincipal(url: string): string {
  return '/' + (url.split('?')[0].split('/')[1] ?? '');
}

export function rotaPermitida(role: string | null | undefined, url: string): boolean {
  const liberadas = role ? ROTAS_POR_PERFIL[role] : undefined;
  if (!liberadas) return false;
  return liberadas.includes(segmentoPrincipal(url));
}

export function rotaInicial(role: string | null | undefined): string {
  return (role && ROTA_INICIAL[role]) || '/dashboard';
}

/** Rota de entrada do modo atual: ADMIN_GLOBAL sem unidade ativa usa o painel da plataforma. */
export function rotaInicialDoModo(role: string | null | undefined, estabelecimentoAtivoId: number | null): string {
  if (role === 'ADMIN_GLOBAL' && estabelecimentoAtivoId === null) return '/platform-dashboard';
  return rotaInicial(role);
}

export function perfilSomenteLeituraDeCadastros(role: string | null | undefined): boolean {
  return role === 'RECEPCIONISTA' || role === 'MEDICO';
}
