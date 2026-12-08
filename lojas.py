"""Store membership, authorization and transaction helpers for the FastAPI API."""

import hashlib
import secrets
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

import security

router = APIRouter(prefix="/api/lojas")
Perfil = Literal["vendedor", "estoquista"]
ADMIN = "administrador"


@dataclass(frozen=True)
class LojaSessao:
    id: int
    usuario: dict


def loja_selecionada(
    usuario: Annotated[dict, Depends(security.get_current_user)],
    loja_id: Annotated[int | None, Header(alias="X-Loja-Id", ge=1, le=2147483647)] = None,
) -> LojaSessao:
    return LojaSessao(loja_id or usuario["id"], usuario)


Sessao = Annotated[LojaSessao, Depends(loja_selecionada)]


def agora_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def ip_cliente(request: Request) -> str:
    return request.client.host if request.client else "127.0.0.1"


@contextmanager
def transacao_loja(loja_id: int, *, escrita: bool = False):
    """Serialize changes and membership checks for the store in the same transaction."""
    with closing(security.get_db_connection()) as conn, conn:
        if not security.USE_POSTGRES:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("BEGIN IMMEDIATE" if escrita else "BEGIN")
        # Membership checks and store access take place while the store is locked.
        if security.USE_POSTGRES:
            bloqueio = "FOR UPDATE" if escrita else "FOR KEY SHARE"
            conn.execute(f"SELECT id FROM lojas WHERE id = ? {bloqueio}", (loja_id,)).fetchone()
        yield conn


def autorizar(conn, sessao: LojaSessao, *perfis: str) -> str:
    if sessao.id == sessao.usuario["id"]:
        return ADMIN
    membro = conn.execute(
        "SELECT perfil FROM loja_membros WHERE loja_id = ? AND usuario_id = ?",
        (sessao.id, sessao.usuario["id"]),
    ).fetchone()
    if membro is None:
        raise HTTPException(403, detail="Você não tem acesso a esta loja.")
    perfil = membro["perfil"]
    if perfis and perfil not in perfis:
        raise HTTPException(403, detail="Seu perfil não permite esta ação.")
    return perfil


def registrar_evento(
    conn, sessao: LojaSessao, acao: str, detalhes: str, ip: str, *,
    produto=None, anterior=None, nova=None, motivo=None, venda_id=None, alvo_usuario_id=None,
    data=None,
) -> None:
    data = data or agora_utc()
    conn.execute(
        """INSERT INTO trilha_auditoria (
            loja_id, usuario_id, usuario_nome, acao, detalhes, ip, data_hora, ocorrido_em,
            produto_id, produto_nome, quantidade_anterior, quantidade_nova, motivo, venda_id, alvo_usuario_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            sessao.id, sessao.usuario["id"], sessao.usuario["nome"], acao, detalhes, ip, data, data,
            produto["id"] if produto else None, produto["produto"] if produto else None,
            anterior, nova, motivo, venda_id, alvo_usuario_id,
        ),
    )


class CriarConvite(BaseModel):
    email: EmailStr
    perfil: Perfil


class PerfilMembro(BaseModel):
    perfil: Perfil


class RespostaConvite(BaseModel):
    aceitar: bool
    codigo: str = Field("", max_length=64)


@router.get("")
def listar_lojas(usuario: Annotated[dict, Depends(security.get_current_user)]):
    with closing(security.get_db_connection()) as conn:
        lojas = conn.execute(
            """SELECT l.id, COALESCE(NULLIF(TRIM(u.empresa), ''), u.nome) AS nome,
                      u.nome AS administrador, COALESCE(m.perfil, 'administrador') AS perfil
               FROM lojas l JOIN usuarios u ON u.id = l.id
               LEFT JOIN loja_membros m ON m.loja_id = l.id AND m.usuario_id = ?
               WHERE l.id = ? OR m.usuario_id IS NOT NULL
               ORDER BY CASE WHEN l.id = ? THEN 0 ELSE 1 END, nome, l.id""",
            (usuario["id"], usuario["id"], usuario["id"]),
        ).fetchall()
        convites = conn.execute(
            """SELECT c.id, c.loja_id, c.perfil,
                      COALESCE(NULLIF(TRIM(u.empresa), ''), u.nome) AS loja, u.nome AS administrador
               FROM loja_convites c JOIN usuarios u ON u.id = c.loja_id
               WHERE c.estado = 'pendente' AND c.email = ? AND c.loja_id <> ?
               ORDER BY c.id DESC""",
            (usuario["email"].strip().lower(), usuario["id"]),
        ).fetchall()
    return {"lojas": [dict(l) for l in lojas], "convites": [dict(c) for c in convites]}


@router.get("/equipe")
def listar_equipe(sessao: Sessao):
    with transacao_loja(sessao.id) as conn:
        autorizar(conn, sessao, ADMIN)
        membros = conn.execute(
            """SELECT u.id, u.nome, u.email, m.perfil FROM loja_membros m
               JOIN usuarios u ON u.id = m.usuario_id WHERE m.loja_id = ? ORDER BY u.nome, u.id""",
            (sessao.id,),
        ).fetchall()
        convites = conn.execute(
            """SELECT id, email, perfil, criado_em FROM loja_convites
               WHERE loja_id = ? AND estado = 'pendente' ORDER BY id DESC""",
            (sessao.id,),
        ).fetchall()
    return {
        "administrador": {"id": sessao.usuario["id"], "nome": sessao.usuario["nome"]},
        "membros": [dict(m) for m in membros],
        "convites": [dict(c) for c in convites],
    }


@router.post("/convites", status_code=201)
def criar_convite(req: CriarConvite, sessao: Sessao, request: Request):
    email = req.email.strip().lower()
    with transacao_loja(sessao.id, escrita=True) as conn:
        autorizar(conn, sessao, ADMIN)
        usuario = conn.execute(
            "SELECT id FROM usuarios WHERE lower(email) = ?", (email,)
        ).fetchone()
        if usuario and (
            usuario["id"] == sessao.id
            or conn.execute(
                "SELECT 1 FROM loja_membros WHERE loja_id = ? AND usuario_id = ?",
                (sessao.id, usuario["id"]),
            ).fetchone()
        ):
            raise HTTPException(409, detail="Esta conta já tem acesso à loja.")
        pendente = conn.execute(
            "SELECT id FROM loja_convites WHERE loja_id = ? AND email = ? AND estado = 'pendente'",
            (sessao.id, email),
        ).fetchone()
        if pendente:
            raise HTTPException(409, detail="Já existe um convite pendente para este e-mail.")
        codigo = secrets.token_urlsafe(18)
        codigo_hash = hashlib.sha256(codigo.encode()).hexdigest()
        conn.execute(
            """INSERT INTO loja_convites (loja_id, email, perfil, codigo_hash, criado_em)
               VALUES (?, ?, ?, ?, ?)""",
            (sessao.id, email, req.perfil, codigo_hash, agora_utc()),
        )
        registrar_evento(
            conn, sessao, "CONVITE_CRIADO", f"Convite para {email} como {req.perfil}.",
            ip_cliente(request), alvo_usuario_id=usuario["id"] if usuario else None,
        )
    return {"codigo": codigo}


@router.put("/convites/{convite_id}/resposta")
def responder_convite(
    convite_id: int, req: RespostaConvite, request: Request,
    usuario: Annotated[dict, Depends(security.get_current_user)],
):
    email = usuario["email"].strip().lower()
    with closing(security.get_db_connection()) as conn:
        convite = conn.execute(
            "SELECT loja_id FROM loja_convites WHERE id = ? AND email = ? AND estado = 'pendente'",
            (convite_id, email),
        ).fetchone()
    if not convite:
        raise HTTPException(404, detail="Convite pendente não encontrado.")

    sessao = LojaSessao(convite["loja_id"], usuario)
    with transacao_loja(sessao.id, escrita=True) as conn:
        convite = conn.execute(
            """SELECT perfil, codigo_hash FROM loja_convites
               WHERE id = ? AND loja_id = ? AND email = ? AND estado = 'pendente'""",
            (convite_id, sessao.id, email),
        ).fetchone()
        if not convite or sessao.id == usuario["id"]:
            raise HTTPException(404, detail="Convite pendente não encontrado.")
        if req.aceitar:
            informado = hashlib.sha256(req.codigo.strip().encode()).hexdigest()
            if not secrets.compare_digest(informado, convite["codigo_hash"]):
                raise HTTPException(400, detail="Código de convite inválido.")
            conn.execute(
                "INSERT INTO loja_membros (loja_id, usuario_id, perfil) VALUES (?, ?, ?)",
                (sessao.id, usuario["id"], convite["perfil"]),
            )

        estado = "aceito" if req.aceitar else "recusado"
        conn.execute("UPDATE loja_convites SET estado = ? WHERE id = ?", (estado, convite_id))
        registrar_evento(
            conn, sessao, f"CONVITE_{estado.upper()}",
            f"Convite para {email} como {convite['perfil']} {estado}.",
            ip_cliente(request), alvo_usuario_id=usuario["id"],
        )
    return {"estado": estado, "loja_id": sessao.id}


@router.delete("/convites/{convite_id}")
def cancelar_convite(convite_id: int, sessao: Sessao, request: Request):
    with transacao_loja(sessao.id, escrita=True) as conn:
        autorizar(conn, sessao, ADMIN)
        convite = conn.execute(
            """UPDATE loja_convites SET estado = 'cancelado'
               WHERE id = ? AND loja_id = ? AND estado = 'pendente' RETURNING email, perfil""",
            (convite_id, sessao.id),
        ).fetchone()
        if not convite:
            raise HTTPException(404, detail="Convite pendente não encontrado.")
        destinatario = conn.execute(
            "SELECT id FROM usuarios WHERE lower(email) = ?", (convite["email"],)
        ).fetchone()
        registrar_evento(
            conn, sessao, "CONVITE_CANCELADO",
            f"Convite para {convite['email']} como {convite['perfil']} cancelado.", ip_cliente(request),
            alvo_usuario_id=destinatario["id"] if destinatario else None,
        )
    return {"estado": "cancelado"}


@router.put("/equipe/{usuario_id}")
@router.delete("/equipe/{usuario_id}")
def editar_membro(usuario_id: int, sessao: Sessao, request: Request, req: PerfilMembro | None = None):
    removendo = request.method == "DELETE"
    if not removendo and req is None:
        raise HTTPException(422, detail="Informe o novo perfil.")
    with transacao_loja(sessao.id, escrita=True) as conn:
        autorizar(conn, sessao, ADMIN)
        membro = conn.execute(
            """SELECT u.nome, m.perfil FROM loja_membros m JOIN usuarios u ON u.id = m.usuario_id
               WHERE m.loja_id = ? AND m.usuario_id = ?""",
            (sessao.id, usuario_id),
        ).fetchone()
        if not membro:
            raise HTTPException(404, detail="Membro ativo não encontrado.")
        if removendo:
            conn.execute(
                "DELETE FROM loja_membros WHERE loja_id = ? AND usuario_id = ?",
                (sessao.id, usuario_id),
            )
            acao = "MEMBRO_REMOVIDO"
            detalhes = f"Acesso de {membro['nome']} ({membro['perfil']}) removido."
        elif req.perfil != membro["perfil"]:
            conn.execute(
                "UPDATE loja_membros SET perfil = ? WHERE loja_id = ? AND usuario_id = ?",
                (req.perfil, sessao.id, usuario_id),
            )
            acao = "PERFIL_ALTERADO"
            detalhes = f"Perfil de {membro['nome']} alterado de {membro['perfil']} para {req.perfil}."
        else:
            return {"status": "ok"}
        registrar_evento(conn, sessao, acao, detalhes, ip_cliente(request), alvo_usuario_id=usuario_id)
    return {"status": "ok"}
