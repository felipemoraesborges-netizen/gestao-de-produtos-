import React, { useEffect, useState } from 'react';
import { listarVendas, cancelarVenda } from '../services/api';
import { card, campo, primario, secundario, textoSecundario, formatarData } from './lojaUi';

const dinheiro = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });

export default function VendasPage({ administrador, onAbrirEstoque, showToast }) {
  const [dados, setDados] = useState(null);
  const [erro, setErro] = useState('');
  const [cursor, setCursor] = useState(null);
  const [cancelamento, setCancelamento] = useState(null);
  const [motivo, setMotivo] = useState('');
  const [ocupado, setOcupado] = useState(false);

  useEffect(() => {
    let ativo = true;
    listarVendas(cursor).then((lista) => { if (ativo) setDados(lista); }).catch((error) => {
      if (ativo) setErro(error.message);
    });
    return () => { ativo = false; };
  }, [cursor]);

  async function confirmar(evento) {
    evento.preventDefault();
    setOcupado(true);
    try {
      const resultado = await cancelarVenda(cancelamento.id, motivo.trim());
      setCancelamento(null);
      setDados(await listarVendas(cursor));
      showToast(resultado.message, 'success');
    } catch (error) {
      showToast(error.message, 'error');
    } finally {
      setOcupado(false);
    }
  }

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 py-8 space-y-6">
      <header className="flex flex-wrap justify-between items-center gap-3">
        <h1 className="text-3xl font-extrabold tracking-tight">{administrador ? 'Vendas da loja' : 'Minhas vendas'}</h1>
        <button className={primario} onClick={onAbrirEstoque}>Registrar venda no estoque</button>
      </header>
      <section className={card}>
        {erro && <p role="alert" className="text-sm text-rose-600">{erro}</p>}
        {!dados && !erro && <p role="status" className={textoSecundario}>Carregando vendas…</p>}
        {dados?.vendas.length === 0 && <p className={textoSecundario}>Nenhuma venda registrada.</p>}
        {dados?.vendas.map((venda) => (
          <div key={venda.id} className="flex flex-wrap justify-between items-center gap-3 py-4 border-b border-slate-200 dark:border-zinc-800">
            <div>
              <p className="font-semibold">#{venda.id} · {venda.produto_nome}</p>
              <p className={textoSecundario}>{formatarData(venda.criada_em)} · {venda.usuario_nome}</p>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <p className={textoSecundario}>{venda.quantidade.toLocaleString('pt-BR')} {venda.unidade} · {dinheiro.format(venda.quantidade * venda.preco_unitario)}</p>
              {venda.cancelada_em ? <span className="text-sm font-semibold text-rose-600">Cancelada</span> :
                administrador && <button className={secundario} onClick={() => { setCancelamento(venda); setMotivo(''); }}>Cancelar venda</button>}
            </div>
          </div>
        ))}
        {(cursor || dados?.antes_de) && (
          <div className="flex gap-3 mt-4">
            {cursor && <button className={secundario} onClick={() => setCursor(null)}>Mais recentes</button>}
            {dados?.antes_de && <button className={secundario} onClick={() => setCursor(dados.antes_de)}>Vendas anteriores</button>}
          </div>
        )}
      </section>

      {cancelamento && (
        <div className="fixed inset-0 z-50 grid place-items-center p-4 bg-slate-950/60">
          <form onSubmit={confirmar} className={`${card} w-full max-w-md space-y-4`} role="dialog" aria-modal="true" aria-labelledby="cancelamento-titulo">
            <h2 id="cancelamento-titulo" className="font-bold text-lg">Cancelar venda #{cancelamento.id}</h2>
            <p className={textoSecundario}>A quantidade será devolvida ao estoque e o cancelamento será registrado no histórico.</p>
            <label className="block space-y-2 text-sm font-semibold">
              <span>Motivo do cancelamento</span>
              <input className={campo} required maxLength={200} value={motivo} onChange={(event) => setMotivo(event.target.value)} />
            </label>
            <div className="flex justify-end gap-2">
              <button disabled={ocupado} type="button" className={secundario} onClick={() => setCancelamento(null)}>Voltar</button>
              <button disabled={ocupado || !motivo.trim()} className={primario}>Confirmar cancelamento</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
