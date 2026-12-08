import React, { useEffect, useState } from 'react';
import { authFetch } from '../services/api';

export default function EquipePage() {
  const [dados, setDados] = useState(null);
  const [erro, setErro] = useState('');
  const [email, setEmail] = useState('');
  const [perfil, setPerfil] = useState('vendedor');
  const [ocupado, setOcupado] = useState(false);

  async function carregar() {
    const res = await authFetch('/api/equipe');
    if (!res.ok) throw new Error('Não foi possível carregar a equipe.');
    setDados(await res.json());
  }
  useEffect(() => { carregar().catch(e => setErro(e.message)); }, []);

  async function alterar(path, method, body) {
    setOcupado(true);
    setErro('');
    try {
      const res = await authFetch('/api/equipe/' + path, {
        method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
      });
      if (!res.ok) {
        const data = await res.json();
        throw new Error(typeof data.detail === 'string' ? data.detail : 'Confira os dados informados.');
      }
      setEmail('');
      await carregar();
    } catch (e) { setErro(e.message); }
    finally { setOcupado(false); }
  }

  const membro = dados?.vinculo;
  return <section className="max-w-3xl mx-auto p-6 space-y-5">
    <h1 className="text-2xl font-bold">Equipe e permissões</h1>
    {erro && <p role="alert">{erro}</p>}
    {dados && <fieldset disabled={ocupado} className="space-y-5">
      {membro ? <div className="space-y-3">
        <p>{membro.ativo ? 'Loja de' : 'Convite para a loja de'} <strong>{dados.responsavel}</strong> · {membro.perfil}</p>
        {!membro.ativo && <button onClick={() => alterar('aceitar','POST')} className="mr-4 underline">Aceitar convite</button>}
        <button onClick={() => alterar(membro.membro,'DELETE')} className="underline">{membro.ativo ? 'Sair da equipe' : 'Recusar convite'}</button>
      </div> : <>
        <p>Administrador da loja · <strong>{dados.responsavel}</strong></p>
        <form className="flex flex-wrap gap-3" onSubmit={e => { e.preventDefault(); alterar('convites','POST',{email,perfil}); }}>
          <input aria-label="E-mail da conta" placeholder="E-mail da conta do funcionário" className="border rounded p-2 text-slate-900" type="email" required value={email} onChange={e => setEmail(e.target.value)} />
          <select aria-label="Perfil" className="border rounded p-2 text-slate-900" value={perfil} onChange={e => setPerfil(e.target.value)}>
            <option value="vendedor">Vendedor</option><option value="estoquista">Estoquista</option>
          </select>
          <button className="rounded px-4 bg-blue-700 text-white">Convidar</button>
        </form>
        <p>O convite aparece em Equipe na conta do funcionário.</p>
        <ul>{dados.pessoas.map(p => <li key={p.membro} className="flex flex-wrap gap-3 py-2 border-b">
          <strong>{p.nome}</strong> {p.perfil} · {p.ativo ? 'Ativo' : 'Convite pendente'}
          <button className="underline ml-auto" onClick={() => alterar(p.membro,'DELETE')}>{p.ativo ? 'Remover acesso' : 'Cancelar convite'}</button>
        </li>)}</ul>
      </>}
    </fieldset>}
  </section>;
}
