import React, { useEffect, useState } from 'react';
import ConfirmModal from '../components/ConfirmModal';
import {
  listarEquipe, criarConvite, cancelarConvite, responderConvite,
  alterarPerfilMembro, removerMembro,
} from '../services/api';
import { PERFIS, card, campo, primario, secundario, textoSecundario } from './lojaUi';

const descricaoPerfil = {
  administrador: 'Gerencia equipe, produtos, estoque e vendas. Consulta a auditoria da loja.',
  vendedor: 'Consulta o catálogo e o saldo, registra vendas e acompanha as próprias vendas.',
  estoquista: 'Consulta o catálogo e o saldo, registra entradas, faz conferências e ajusta quantidades.',
};

function OpcoesPerfil() {
  return <><option value="vendedor">Vendedor</option><option value="estoquista">Estoquista</option></>;
}

export default function MinhaLojaPage({ loja, contexto, erro, onRefresh, onTrocarLoja, showToast }) {
  const admin = loja?.perfil === 'administrador';
  const [equipe, setEquipe] = useState(null);
  const [erroEquipe, setErroEquipe] = useState('');
  const [email, setEmail] = useState('');
  const [perfil, setPerfil] = useState('vendedor');
  const [conviteCriado, setConviteCriado] = useState(null);
  const [codigos, setCodigos] = useState({});
  const [ocupado, setOcupado] = useState(false);
  const [confirmacao, setConfirmacao] = useState(null);

  useEffect(() => {
    if (!admin) return;
    let ativa = true;
    listarEquipe().then((dados) => { if (ativa) setEquipe(dados); })
      .catch((error) => { if (ativa) setErroEquipe(error.message); });
    return () => { ativa = false; };
  }, [admin]);

  async function executar(acao) {
    setOcupado(true);
    try {
      await acao();
    } catch (error) {
      showToast(error.message, 'error');
    } finally {
      setOcupado(false);
    }
  }

  async function atualizarEquipe() {
    setEquipe(await listarEquipe());
    setErroEquipe('');
  }

  function enviar(evento) {
    evento.preventDefault();
    executar(async () => {
      const { codigo } = await criarConvite({ email, perfil });
      setConviteCriado({ codigo, email });
      setEmail('');
      await atualizarEquipe();
    });
  }

  function responder(convite, aceitar) {
    executar(async () => {
      const resultado = await responderConvite(convite.id, { aceitar, codigo: codigos[convite.id] || '' });
      await onRefresh();
      if (aceitar) onTrocarLoja(resultado.loja_id);
      showToast(aceitar ? 'Convite aceito. Você já pode acessar a loja.' : 'Convite recusado.', 'success');
    });
  }

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-8 space-y-6">
      <header>
        <p className={textoSecundario}>Minha loja</p>
        <h1 className="text-3xl font-extrabold tracking-tight">Equipe e permissões</h1>
      </header>

      <section className={card}>
        <label className="block max-w-md space-y-2">
          <span className="text-sm font-semibold">Loja em uso</span>
          <select className={campo} value={loja?.id || ''} onChange={(event) => onTrocarLoja(Number(event.target.value))}>
            {!loja && <option value="" disabled>Selecione uma loja</option>}
            {contexto?.lojas.map((item) => (
              <option key={item.id} value={item.id}>
                {item.nome} · {PERFIS[item.perfil]}{item.perfil !== 'administrador' ? ` (${item.administrador})` : ''}
              </option>
            ))}
          </select>
        </label>
        {loja && <p className={`mt-3 ${textoSecundario}`}>{descricaoPerfil[loja.perfil]}</p>}
        {erro && <p role="alert" className="mt-3 text-sm text-rose-600">{erro} <button onClick={onRefresh} className="underline">Atualizar lojas</button></p>}
      </section>

      <section className={card}>
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-bold">Convites recebidos</h2>
          <button className={secundario} onClick={onRefresh}>Atualizar convites</button>
        </div>
        {!contexto && !erro && <p className={`mt-3 ${textoSecundario}`}>Carregando convites…</p>}
        {contexto?.convites.length === 0 && <p className={`mt-3 ${textoSecundario}`}>Você não tem convites pendentes.</p>}
        {contexto?.convites.map((convite) => (
          <form key={convite.id} onSubmit={(event) => { event.preventDefault(); responder(convite, true); }}
            className="mt-4 flex flex-wrap items-end justify-between gap-3 border-t border-slate-200 pt-4 dark:border-zinc-800">
            <div>
              <p className="font-bold">{convite.loja}</p>
              <p className={textoSecundario}>{PERFIS[convite.perfil]} · Administrador {convite.administrador}</p>
            </div>
            <label className="space-y-1 text-sm font-semibold">
              <span className="block">Código de convite</span>
              <input className={campo} required autoComplete="off" value={codigos[convite.id] || ''}
                onChange={(event) => setCodigos({ ...codigos, [convite.id]: event.target.value })} />
            </label>
            <div className="flex gap-2">
              <button disabled={ocupado} type="submit" className={primario}>Aceitar</button>
              <button disabled={ocupado} type="button" className={secundario} onClick={() => responder(convite, false)}>Recusar</button>
            </div>
          </form>
        ))}
      </section>

      {admin && (
        <>
          <section className={card}>
            <h2 className="text-lg font-bold">Convidar funcionário</h2>
            <form onSubmit={enviar} className="mt-4 grid items-end gap-3 sm:grid-cols-[1fr_12rem_auto]">
              <label className="block space-y-2 text-sm font-semibold">
                <span>E-mail do funcionário</span>
                <input type="email" required className={campo} value={email} onChange={(event) => setEmail(event.target.value)} />
              </label>
              <div className="space-y-2 text-sm font-semibold">
                <label className="block" htmlFor="perfil-convite">Perfil</label>
                <select id="perfil-convite" className={campo} value={perfil}
                  onChange={(event) => setPerfil(event.target.value)}><OpcoesPerfil /></select>
              </div>
              <button disabled={ocupado} className={primario}>Criar convite</button>
            </form>
            {conviteCriado && (
              <div role="status" className="mt-4 rounded-xl border border-brand-200 bg-brand-50 p-4 dark:border-brand-800 dark:bg-zinc-950">
                <p className="text-sm">Envie este código diretamente a <strong>{conviteCriado.email}</strong>. Ele é necessário para aceitar o convite.</p>
                <code className="mt-2 block select-all break-all text-base font-semibold">{conviteCriado.codigo}</code>
              </div>
            )}
          </section>

          <section className={card}>
            <h2 className="text-lg font-bold">Convites pendentes</h2>
            {equipe?.convites.length === 0 && <p className={`mt-3 ${textoSecundario}`}>Nenhum convite pendente.</p>}
            {equipe?.convites.map((convite) => (
              <div key={convite.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 mt-4 pt-4 dark:border-zinc-800">
                <div className="min-w-0 break-words">
                  <p className="font-semibold">{convite.email}</p>
                  <p className={textoSecundario}>{PERFIS[convite.perfil]}</p>
                </div>
                <button disabled={ocupado} className={secundario} onClick={() => setConfirmacao({
                  titulo: 'Cancelar convite', mensagem: `Cancelar o convite para ${convite.email}?`,
                  acao: () => cancelarConvite(convite.id),
                })}>Cancelar convite</button>
              </div>
            ))}
          </section>

          <section className={card}>
            <h2 className="text-lg font-bold">Membros ativos</h2>
            {erroEquipe && <p role="alert" className="mt-3 text-sm text-rose-600">{erroEquipe} <button className="underline" onClick={() => executar(atualizarEquipe)}>Tentar novamente</button></p>}
            {!equipe && !erroEquipe && <p className={`mt-3 ${textoSecundario}`}>Carregando equipe…</p>}
            {equipe && <>
              <div className="mt-4 flex items-center justify-between gap-3 border-t border-slate-200 pt-4 dark:border-zinc-800">
                <p className="font-semibold">{equipe.administrador.nome}</p><span className={textoSecundario}>Administrador</span>
              </div>
              {equipe.membros.map((membro) => (
                <div key={membro.id} className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4 dark:border-zinc-800">
                  <div className="min-w-0 break-words">
                    <p className="font-semibold">{membro.nome}</p><p className={textoSecundario}>{membro.email}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <select aria-label={`Perfil de ${membro.nome}`} disabled={ocupado} value={membro.perfil}
                      className={`${campo} max-w-40`} onChange={(event) => {
                        const novoPerfil = event.target.value;
                        executar(async () => {
                          await alterarPerfilMembro(membro.id, novoPerfil);
                          await atualizarEquipe();
                          showToast('Perfil atualizado.', 'success');
                        });
                      }}><OpcoesPerfil /></select>
                    <button disabled={ocupado} className={secundario} onClick={() => setConfirmacao({
                      titulo: 'Remover acesso', mensagem: `${membro.nome} perderá acesso à loja. As atividades anteriores continuarão na auditoria.`,
                      acao: () => removerMembro(membro.id),
                    })}>Remover acesso</button>
                  </div>
                </div>
              ))}
            </>}
          </section>
        </>
      )}
      <ConfirmModal isOpen={Boolean(confirmacao)} title={confirmacao?.titulo} message={confirmacao?.mensagem}
        onCancel={() => setConfirmacao(null)} onConfirm={() => {
          const { acao } = confirmacao;
          setConfirmacao(null);
          executar(async () => { await acao(); await atualizarEquipe(); });
        }} />
    </div>
  );
}
