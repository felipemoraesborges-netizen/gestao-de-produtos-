from contextlib import closing
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr

import security

router = APIRouter(prefix="/api/equipe")
DDL = """CREATE TABLE IF NOT EXISTS equipe (
    membro INTEGER PRIMARY KEY REFERENCES usuarios(id),
    loja INTEGER NOT NULL REFERENCES usuarios(id),
    perfil TEXT NOT NULL CHECK (perfil IN ('vendedor','estoquista')),
    ativo INTEGER NOT NULL DEFAULT 0 CHECK (ativo IN (0,1)),
    CHECK (membro <> loja)
)"""


def vinculo(conn, usuario):
    return conn.execute("SELECT * FROM equipe WHERE membro=?", (usuario,)).fetchone()


def contexto(request: Request, user=Depends(security.get_current_user)):
    with closing(security.get_db_connection()) as conn:
        membro = vinculo(conn, user["id"])
    if not membro or not membro["ativo"]:
        return {**user, "perfil_loja": "administrador"}
    perfil = membro["perfil"]
    caminho = request.url.path.rstrip("/")
    if "/auditoria" in caminho or (request.method != "GET" and
        (request.method == "DELETE" or (perfil == "vendedor" and not caminho.endswith("/movimentar")))):
        raise HTTPException(403, "Seu perfil não permite esta operação.")
    return {**user, "id": membro["loja"], "nome": f"{user['nome']} (@{user['usuario']}, #{user['id']})",
            "perfil_loja": perfil}


class Convite(BaseModel):
    email: EmailStr
    perfil: Literal["vendedor", "estoquista"]


def iniciar_alteracao(conn):
    if security.USE_POSTGRES:
        conn.execute("LOCK TABLE equipe IN SHARE ROW EXCLUSIVE MODE")
    else:
        conn.execute("BEGIN IMMEDIATE")


def evento(conn, loja, user, detalhe):
    conn.execute("""INSERT INTO trilha_auditoria
        (usuario_id,usuario_nome,acao,detalhes,data_hora) VALUES (?,?,?,?,?)""",
        (loja, user["nome"], "EQUIPE", f"Conta #{user['id']}: {detalhe}",
         datetime.now().strftime("%d/%m/%Y %H:%M:%S")))


@router.get("")
def equipe(user=Depends(security.get_current_user)):
    with closing(security.get_db_connection()) as conn:
        membro = vinculo(conn, user["id"])
        loja = membro["loja"] if membro else user["id"]
        dono = conn.execute("SELECT nome FROM usuarios WHERE id=?", (loja,)).fetchone()
        admin = not membro or not membro["ativo"]
        pessoas = conn.execute("""SELECT membro,nome,perfil,ativo FROM equipe
            JOIN usuarios ON usuarios.id=equipe.membro WHERE loja=? ORDER BY nome""",
            (user["id"],)).fetchall() if admin else []
        return {"administrador": admin, "responsavel": dono["nome"],
                "vinculo": dict(membro) if membro else None, "pessoas": [dict(p) for p in pessoas]}


@router.post("/convites")
def convidar(req: Convite, user=Depends(security.get_current_user)):
    with closing(security.get_db_connection()) as conn:
        iniciar_alteracao(conn)
        if vinculo(conn, user["id"]):
            raise HTTPException(403, "Resolva seu vínculo atual antes de convidar.")
        pessoa = conn.execute("SELECT id FROM usuarios WHERE lower(email)=?", (str(req.email).lower(),)).fetchone()
        if not pessoa:
            raise HTTPException(404, "Peça ao funcionário para criar sua conta primeiro.")
        alvo = pessoa["id"]
        if alvo == user["id"] or vinculo(conn, alvo) or conn.execute(
                "SELECT membro FROM equipe WHERE loja=?", (alvo,)).fetchone():
            raise HTTPException(409, "Esta conta já possui equipe ou convite.")
        conn.execute("INSERT INTO equipe(membro,loja,perfil) VALUES(?,?,?)", (alvo,user["id"],req.perfil))
        evento(conn,user["id"],user,f"Convidou conta #{alvo} como {req.perfil}.")
        conn.commit()
    return {"ok": True}


@router.post("/aceitar")
def aceitar(user=Depends(security.get_current_user)):
    with closing(security.get_db_connection()) as conn:
        iniciar_alteracao(conn)
        membro = vinculo(conn,user["id"])
        if not membro or membro["ativo"]:
            raise HTTPException(409, "Nenhum convite pendente.")
        conn.execute("UPDATE equipe SET ativo=1 WHERE membro=?", (user["id"],))
        evento(conn,membro["loja"],user,"Aceitou o convite.")
        conn.commit()
    return {"ok": True}


@router.delete("/{membro_id}")
def remover(membro_id: int, user=Depends(security.get_current_user)):
    with closing(security.get_db_connection()) as conn:
        iniciar_alteracao(conn)
        membro = vinculo(conn,membro_id)
        if not membro or user["id"] not in (membro_id,membro["loja"]):
            raise HTTPException(404, "Vínculo não encontrado.")
        conn.execute("DELETE FROM equipe WHERE membro=?", (membro_id,))
        evento(conn,membro["loja"],user,f"Encerrou vínculo da conta #{membro_id}.")
        conn.commit()
    return {"ok": True}
