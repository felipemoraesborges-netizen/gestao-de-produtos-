export const PERFIS = {
  administrador: 'Administrador',
  vendedor: 'Vendedor',
  estoquista: 'Estoquista',
};

export const card = 'rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-zinc-800 dark:bg-zinc-900';
export const campo = 'w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-black placeholder:text-slate-600 dark:border-zinc-700 dark:bg-zinc-950 dark:text-white dark:placeholder:text-zinc-400';
export const primario = 'rounded-xl bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-50';
export const secundario = 'rounded-xl border border-slate-300 px-3 py-2 text-sm font-semibold hover:bg-slate-100 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800';
export const textoSecundario = 'text-sm text-slate-600 dark:text-zinc-400';

export function formatarData(data) {
  if (!data?.endsWith('Z')) return data || '—';
  return new Intl.DateTimeFormat('pt-BR', {
    dateStyle: 'short', timeStyle: 'medium', timeZone: 'America/Sao_Paulo',
  }).format(new Date(data));
}

export function rotuloAcao(acao) {
  const rotulos = {
    CADASTRO_ESTOQUE_ITEM: 'Produto cadastrado',
    EDICAO_ESTOQUE_ITEM: 'Produto editado',
    EXCLUSAO_ESTOQUE_ITEM: 'Produto excluído',
    MOVIMENTACAO_ENTRADA: 'Entrada de estoque',
    MOVIMENTACAO_SAIDA: 'Saída de estoque',
    MOVIMENTACAO_AJUSTE: 'Ajuste de estoque',
    MOVIMENTACAO_CONFERENCIA: 'Conferência de estoque',
    INCORPORACAO_ESTOQUE: 'Entrada por NF-e',
    VENDA_CONFIRMADA: 'Venda confirmada',
    VENDA_CANCELADA: 'Venda cancelada',
    CONVITE_CRIADO: 'Convite criado',
    CONVITE_ACEITO: 'Convite aceito',
    CONVITE_RECUSADO: 'Convite recusado',
    CONVITE_CANCELADO: 'Convite cancelado',
    PERFIL_ALTERADO: 'Perfil alterado',
    MEMBRO_REMOVIDO: 'Acesso removido',
  };
  return rotulos[acao] || acao.toLowerCase().replaceAll('_', ' ');
}
