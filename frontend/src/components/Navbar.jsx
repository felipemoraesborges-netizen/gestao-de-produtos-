import React from 'react';
import {
  Package, BarChart3, FileText, User, LogOut, Sparkles,
  Building2, Boxes, ShieldCheck, Sun, Moon, ShoppingCart, Users,
} from 'lucide-react';

export default function Navbar({
  activeTab, setActiveTab, user, loja, onLogout, convites = 0,
  alertaEstoqueCount = 0, theme = 'light', onToggleTheme,
}) {
  const admin = loja?.perfil === 'administrador';
  const tabs = [
    (admin || loja?.perfil === 'estoquista') && ['pricing', 'Precificação', Sparkles],
    loja && ['inventory', 'Estoque', Boxes, alertaEstoqueCount],
    (admin || loja?.perfil === 'vendedor') && ['sales', 'Vendas', ShoppingCart],
    admin && ['reports', 'Relatórios', BarChart3],
    (admin || loja?.perfil === 'estoquista') && ['history', 'Histórico NF-e', FileText],
    admin && ['audit', 'Auditoria', ShieldCheck],
    ['team', 'Minha loja', Users, convites],
  ].filter(Boolean);

  return (
    <header className="sticky top-0 z-40 bg-slate-900/95 dark:bg-zinc-950/95 backdrop-blur-md border-b border-white/10 shadow-md text-white">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between gap-3 min-h-16 py-2">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-10 h-10 shrink-0 rounded-xl bg-gradient-to-tr from-brand-600 to-cyan-400 flex items-center justify-center shadow-lg shadow-brand-500/20">
              <Package className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <div className="font-extrabold text-base sm:text-lg tracking-tight">Gestão de Produtos</div>
              <p className="text-xs text-slate-300 flex items-center gap-1.5">
                <Building2 className="w-3 h-3 shrink-0" />
                <span className="truncate">{loja?.nome || 'Minha loja'}</span>
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <button type="button" onClick={onToggleTheme} aria-label="Alternar tema de cor" className="p-2 rounded-xl bg-white/5 text-slate-300 hover:text-white border border-white/10">
              {theme === 'dark' ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
            </button>
            <button type="button" onClick={() => setActiveTab('profile')} aria-label="Meu perfil" className="flex items-center gap-2 rounded-xl bg-white/5 py-1 px-2 border border-white/10">
              <User className="w-4 h-4" />
              <span className="hidden sm:block text-xs font-semibold max-w-32 truncate">{user.nome}</span>
            </button>
            <button type="button" onClick={onLogout} aria-label="Sair do sistema" className="p-2 rounded-xl bg-white/5 hover:bg-rose-500/20 text-slate-300 border border-white/10">
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>

        <nav aria-label="Navegação principal" className="flex items-center gap-1 pb-2.5 overflow-x-auto">
          {tabs.map(([id, label, Icon, count]) => (
            <button key={id} type="button" onClick={() => setActiveTab(id)}
              aria-current={activeTab === id ? 'page' : undefined}
              className={`inline-flex shrink-0 items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold transition-colors ${activeTab === id ? 'bg-brand-600 text-white' : 'text-slate-300 hover:text-white hover:bg-white/10'}`}>
              <Icon className="w-3.5 h-3.5" />
              {label}
              {count > 0 && <span className="px-1.5 rounded-full bg-amber-400 text-slate-950 text-[10px] font-bold">{count}</span>}
            </button>
          ))}
        </nav>
      </div>
    </header>
  );
}
