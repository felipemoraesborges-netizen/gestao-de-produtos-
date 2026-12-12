import React, { useEffect, useState } from 'react';
import { Download } from 'lucide-react';
import { getAuditoriaLogs, getAuditoriaFiltros, downloadAuditoriaCsv } from '../services/api';
import { card, campo, primario, secundario, textoSecundario, formatarData, rotuloAcao } from './lojaUi';

const inicial = { funcionario_id: '', produto_id: '', tipo: '', inicio: '', fim: '', termo: '' };
const LIMITE = 50;

export default function AuditPage({ showToast }) {
  const [opcoes, setOpcoes] = useState({ funcionarios: [], produtos: [], acoes: [] });
  const [rascunho, setRascunho] = useState(inicial);
  const [filtros, setFiltros] = useState(inicial);
  const [pagina, setPagina] = useState(0);
  const [dados, setDados] = useState(null);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    getAuditoriaFiltros(controller.signal).then(setOpcoes).catch((error) => {
      if (!controller.signal.aborted) showToast(error.message, 'error');
    });
    return () => controller.abort();
  }, [showToast]);

  useEffect(() => {
    const controller = new AbortController();
    setCarregando(true);
    setErro('');
    getAuditoriaLogs({ ...filtros, limit: LIMITE, offset: pagina * LIMITE }, controller.signal)
      .then(setDados)
      .catch((error) => { if (!controller.signal.aborted) setErro(error.message); })
      .finally(() => { if (!controller.signal.aborted) setCarregando(false); });
    return () => controller.abort();
  }, [filtros, pagina]);

  function preencher(evento) {
    const { name, value } = evento.target;
    setRascunho((anterior) => ({ ...anterior, [name]: value }));
  }

  async function exportar() {
    try {
      await downloadAuditoriaCsv(filtros);
    } catch (error) {
      showToast(error.message, 'error');
    }
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-8 space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className={textoSecundario}>Minha loja</p>
          <h1 className="text-3xl font-extrabold tracking-tight">Histórico de atividades</h1>
        </div>
        <button onClick={exportar} className={`${secundario} inline-flex items-center gap-2`}>
          <Download className="w-4 h-4" /> Exportar CSV
        </button>
      </header>

      <form className={`${card} grid sm:grid-cols-2 lg:grid-cols-3 gap-4`} onSubmit={(evento) => {
        evento.preventDefault();
        setPagina(0);
        setFiltros({ ...rascunho });
      }}>
        <label className="block space-y-2 text-sm font-semibold">
          <span>Funcionário</span>
          <select name="funcionario_id" value={rascunho.funcionario_id} onChange={preencher} className={campo}>
            <option value="">Todos</option>
            {opcoes.funcionarios.map((f) => <option key={f.id} value={f.id}>{f.nome} (#{f.id})</option>)}
          </select>
        </label>
        <label className="block space-y-2 text-sm font-semibold">
          <span>Produto</span>
          <select name="produto_id" value={rascunho.produto_id} onChange={preencher} className={campo}>
            <option value="">Todos</option>
            {opcoes.produtos.map((p) => <option key={p.id} value={p.id}>{p.nome} (#{p.id})</option>)}
          </select>
        </label>
        <label className="block space-y-2 text-sm font-semibold">
          <span>Tipo de ação</span>
          <select name="tipo" value={rascunho.tipo} onChange={preencher} className={campo}>
            <option value="">Todas</option>
            {opcoes.acoes.map((acao) => <option key={acao} value={acao}>{rotuloAcao(acao)}</option>)}
          </select>
        </label>
        <label className="block space-y-2 text-sm font-semibold">
          <span>De</span><input type="date" name="inicio" value={rascunho.inicio} onChange={preencher} className={campo} />
        </label>
        <label className="block space-y-2 text-sm font-semibold">
          <span>Até</span><input type="date" name="fim" min={rascunho.inicio || undefined} value={rascunho.fim} onChange={preencher} className={campo} />
        </label>
        <label className="block space-y-2 text-sm font-semibold">
          <span>Buscar nos detalhes</span><input name="termo" maxLength={200} value={rascunho.termo} onChange={preencher} className={campo} />
        </label>
        <div className="flex gap-2 sm:col-span-2 lg:col-span-3">
          <button className={primario}>Filtrar</button>
          <button type="button" className={secundario} onClick={() => { setRascunho(inicial); setFiltros(inicial); setPagina(0); }}>Limpar filtros</button>
        </div>
      </form>

      <section className={card}>
        {carregando ? <p role="status" className={textoSecundario}>Carregando atividades…</p> : erro ?
          <p role="alert" className="text-sm text-rose-600">{erro}</p> : !dados?.logs.length ?
            <p className={textoSecundario}>Nenhum registro para os filtros selecionados.</p> : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[48rem] text-left text-sm">
                    <thead className="text-xs text-slate-600 dark:text-zinc-400">
                      <tr><th className="p-3">Data e hora</th><th className="p-3">Responsável</th>
                        <th className="p-3">Ação</th><th className="p-3">Produto</th><th className="p-3">Saldo</th>
                        <th className="p-3">Motivo e detalhes</th></tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200 dark:divide-zinc-800">
                      {dados.logs.map((log) => (
                        <tr key={log.id}>
                          <td className="p-3 whitespace-nowrap">{formatarData(log.data_hora)}<span className="block text-xs text-slate-500">{log.ip}</span></td>
                          <td className="p-3">{log.usuario_nome}{log.usuario_id && <span className="block text-xs text-slate-500">#{log.usuario_id}</span>}</td>
                          <td className="p-3 font-semibold">{rotuloAcao(log.acao)}</td>
                          <td className="p-3">{log.produto_nome || '—'}{log.produto_id && <span className="block text-xs text-slate-500">#{log.produto_id}</span>}</td>
                          <td className="p-3 whitespace-nowrap">{log.quantidade_anterior !== null ?
                            `${log.quantidade_anterior.toLocaleString('pt-BR')} → ${log.quantidade_nova.toLocaleString('pt-BR')}` : '—'}</td>
                          <td className="p-3 break-words"><span>{log.motivo || log.detalhes}</span>
                            {log.motivo && log.detalhes && <span className="block text-xs text-slate-500">{log.detalhes}</span>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="mt-4 flex flex-wrap justify-between items-center gap-3">
                  <p className={textoSecundario}>{pagina * LIMITE + 1}–{pagina * LIMITE + dados.logs.length} de {dados.total} registros</p>
                  <div className="flex gap-2">
                    <button disabled={!pagina} className={secundario} onClick={() => setPagina(pagina - 1)}>Anterior</button>
                    <button disabled={(pagina + 1) * LIMITE >= dados.total} className={secundario} onClick={() => setPagina(pagina + 1)}>Próxima</button>
                  </div>
                </div>
              </>
            )}
      </section>
    </div>
  );
}
