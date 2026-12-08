"""Inventory and sale mutations scoped to the authenticated store."""

import math
import sqlite3
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

import security
from lojas import ADMIN, Sessao, agora_utc, autorizar, ip_cliente, registrar_evento, transacao_loja

router = APIRouter(prefix="/api")


class EstoqueItemRequest(BaseModel):
    id: int | None = None
    codigo: str = Field(min_length=1, max_length=60)
    produto: str = Field(min_length=1, max_length=200)
    unidade: str | None = Field("UN", max_length=20)
    quantidade_atual: float | None = Field(None, ge=0, le=10000000)
    estoque_minimo: float = Field(5.0, ge=0, le=10000000)
    custo_unitario: float = Field(0.0, ge=0, le=100000000)
    preco_venda: float = Field(0.0, ge=0, le=100000000)
    fornecedor_ultimo: str | None = Field("", max_length=150)
    categoria: str | None = Field("Geral", max_length=100)
    motivo: str = Field("", max_length=200)


class MovimentacaoRequest(BaseModel):
    produto_id: int
    tipo: str = Field(pattern=r"^(ENTRADA|SAIDA|AJUSTE|CONFERENCIA|entrada|saida|ajuste|conferencia)$")
    quantidade: float = Field(ge=0, le=10000000)
    motivo: str | None = Field("", max_length=200)
    documento_ref: str | None = Field("", max_length=100)


class IncorporarNfeRequest(BaseModel):
    produtos: list[dict]
    numero_nota: str | None = Field("", max_length=50)


class VendaRequest(BaseModel):
    produto_id: int
    quantidade: float = Field(gt=0, le=10000000)
    chave_confirmacao: UUID


class CancelamentoRequest(BaseModel):
    motivo: str = Field(min_length=1, max_length=200)


def produto_da_loja(conn, loja_id, produto_id, *, incluir_arquivados=False):
    produto = conn.execute(
        "SELECT * FROM estoque_produtos WHERE id = ? AND usuario_id = ?", (produto_id, loja_id)
    ).fetchone()
    if not produto or (produto["arquivado_em"] and not incluir_arquivados):
        raise HTTPException(404, detail="Produto não encontrado no estoque da loja.")
    return produto


def inserir_id(conn, sql, params):
    cursor = conn.execute(sql + (" RETURNING id" if security.USE_POSTGRES else ""), params)
    return cursor.fetchone()["id"] if security.USE_POSTGRES else cursor.lastrowid


def saldo(produto):
    return float(produto["quantidade_atual"] or 0)


def registrar_movimento(
    conn, sessao, produto, tipo, quantidade, nova, motivo, documento, ip, *,
    acao=None, venda_id=None,
):
    anterior = saldo(produto)
    data = agora_utc()
    conn.execute(
        "UPDATE estoque_produtos SET quantidade_atual = ?, atualizado_em = ? WHERE id = ? AND usuario_id = ?",
        (nova, data, produto["id"], sessao.id),
    )
    conn.execute(
        """INSERT INTO estoque_movimentacoes (
            loja_id, produto_id, produto_nome, codigo, tipo, quantidade, quantidade_anterior,
            quantidade_nova, motivo, documento_ref, venda_id, usuario_id, usuario_nome, data_hora
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            sessao.id, produto["id"], produto["produto"], produto["codigo"], tipo,
            quantidade, anterior, nova, motivo, documento, venda_id, sessao.usuario["id"],
            sessao.usuario["nome"], data,
        ),
    )
    registrar_evento(
        conn, sessao, acao or f"MOVIMENTACAO_{tipo}", documento or tipo, ip, produto=produto,
        anterior=anterior, nova=nova, motivo=motivo, venda_id=venda_id, data=data,
    )
    return {"quantidade_anterior": anterior, "quantidade_nova": nova}


def novo_saldo(anterior, delta):
    return float(Decimal(str(anterior)) + Decimal(str(delta)))


@router.post("/estoque/item")
def save_estoque_item(req: EstoqueItemRequest, request: Request, sessao: Sessao):
    codigo, nome = req.codigo.strip(), req.produto.strip()
    if not codigo or not nome:
        raise HTTPException(422, detail="Informe o código e o nome do produto.")
    ip = ip_cliente(request)
    agora = agora_utc()
    cadastro = (
        codigo, nome, (req.unidade or "").strip() or "UN", req.estoque_minimo,
        req.custo_unitario, req.preco_venda, req.fornecedor_ultimo or "", req.categoria or "Geral",
    )
    try:
        with transacao_loja(sessao.id, escrita=True) as conn:
            autorizar(conn, sessao, ADMIN)
            if req.id is not None:
                item = produto_da_loja(conn, sessao.id, req.id)
                conn.execute(
                    """UPDATE estoque_produtos SET codigo = ?, produto = ?, unidade = ?, estoque_minimo = ?,
                           custo_unitario = ?, preco_venda = ?, fornecedor_ultimo = ?, categoria = ?, atualizado_em = ?
                       WHERE id = ? AND usuario_id = ?""",
                    (*cadastro, agora, req.id, sessao.id),
                )
                produto = {"id": req.id, "produto": nome, "codigo": codigo, "quantidade_atual": saldo(item)}
                registrar_evento(conn, sessao, "EDICAO_ESTOQUE_ITEM", f"Código {codigo}.", ip, produto=produto)
                if req.quantidade_atual is not None and req.quantidade_atual != saldo(item):
                    if not req.motivo.strip():
                        raise HTTPException(422, detail="Informe o motivo do ajuste de estoque.")
                    registrar_movimento(
                        conn, sessao, produto, "AJUSTE", req.quantidade_atual, req.quantidade_atual,
                        req.motivo.strip(), "", ip,
                    )
                return {"message": "Produto de estoque atualizado com sucesso!"}

            arquivado = conn.execute(
                """SELECT id, quantidade_atual FROM estoque_produtos
                   WHERE usuario_id = ? AND codigo = ? AND arquivado_em IS NOT NULL""",
                (sessao.id, codigo),
            ).fetchone()
            if arquivado:
                produto_id = arquivado["id"]
                anterior = saldo(arquivado)
                conn.execute(
                    """UPDATE estoque_produtos SET codigo = ?, produto = ?, unidade = ?, estoque_minimo = ?,
                       custo_unitario = ?, preco_venda = ?, fornecedor_ultimo = ?, categoria = ?,
                       atualizado_em = ?, arquivado_em = NULL WHERE id = ? AND usuario_id = ?""",
                    (*cadastro, agora, produto_id, sessao.id),
                )
            else:
                produto_id = inserir_id(
                    conn,
                    """INSERT INTO estoque_produtos (
                        codigo, produto, unidade, estoque_minimo, custo_unitario, preco_venda,
                        fornecedor_ultimo, categoria, usuario_id, criado_em, atualizado_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (*cadastro, sessao.id, agora, agora),
                )
                anterior = 0
            produto = {"id": produto_id, "produto": nome, "codigo": codigo, "quantidade_atual": anterior}
            registrar_evento(conn, sessao, "CADASTRO_ESTOQUE_ITEM", f"Código {codigo}.", ip, produto=produto)
            quantidade = (req.quantidade_atual if req.quantidade_atual is not None else anterior)
            if quantidade != anterior:
                registrar_movimento(
                    conn, sessao, produto, "AJUSTE" if arquivado else "ENTRADA", quantidade, quantidade,
                    "Saldo informado no cadastro", "Cadastro manual", ip,
                )
            return {"message": "Produto cadastrado com sucesso no estoque!", "id": produto_id}
    except sqlite3.IntegrityError as exc:
        if "estoque_produtos.codigo, estoque_produtos.usuario_id" not in str(exc) and (
            "estoque_produtos_codigo_usuario_id_key" not in str(exc)
        ):
            raise
        raise HTTPException(400, detail="Já existe um produto com este código na loja.") from exc


@router.delete("/estoque/{produto_id}")
def delete_estoque_item(produto_id: int, request: Request, sessao: Sessao):
    with transacao_loja(sessao.id, escrita=True) as conn:
        autorizar(conn, sessao, ADMIN)
        item = produto_da_loja(conn, sessao.id, produto_id)
        data = agora_utc()
        conn.execute(
            """UPDATE estoque_produtos SET arquivado_em = ?, atualizado_em = ?, quantidade_atual = 0
               WHERE id = ? AND usuario_id = ?""", (data, data, produto_id, sessao.id),
        )
        registrar_evento(
            conn, sessao, "EXCLUSAO_ESTOQUE_ITEM", f"Código {item['codigo']}.", ip_cliente(request),
            produto=item, anterior=saldo(item), nova=0, motivo="Exclusão do cadastro",
        )
    return {"message": "Produto removido do estoque com sucesso!"}


@router.post("/estoque/movimentar")
def movimentar_estoque(req: MovimentacaoRequest, request: Request, sessao: Sessao):
    with transacao_loja(sessao.id, escrita=True) as conn:
        tipo = req.tipo.upper()
        if tipo == "SAIDA":
            autorizar(conn, sessao, ADMIN)
        else:
            autorizar(conn, sessao, ADMIN, "estoquista")
        produto = produto_da_loja(conn, sessao.id, req.produto_id)
        anterior = saldo(produto)
        quantidade = req.quantidade
        motivo = (req.motivo or "").strip()

        if tipo in ("AJUSTE", "CONFERENCIA"):
            if not motivo and (tipo == "AJUSTE" or quantidade != anterior):
                raise HTTPException(422, detail="Informe o motivo do ajuste de estoque.")
            nova = quantidade
        else:
            if quantidade <= 0:
                raise HTTPException(422, detail="Informe uma quantidade maior que zero.")
            nova = novo_saldo(anterior, quantidade if tipo == "ENTRADA" else -quantidade)
            if nova < 0:
                raise HTTPException(400, detail=f"Saldo insuficiente. Disponível: {anterior}.")

        resultado = registrar_movimento(
            conn, sessao, produto, tipo, quantidade, nova,
            motivo or ("Conferência de estoque" if tipo == "CONFERENCIA" else "Movimentação manual"),
            (req.documento_ref or "").strip(), ip_cliente(request),
        )
    return {"message": "Movimentação de estoque registrada.", **resultado}


@router.post("/estoque/incorporar-nfe")
def incorporar_nfe(req: IncorporarNfeRequest, request: Request, sessao: Sessao):
    incorporados = 0
    documento = f"NF-e {req.numero_nota or ''}".strip()
    with transacao_loja(sessao.id, escrita=True) as conn:
        autorizar(conn, sessao, ADMIN)
        for item in req.produtos:
            codigo = str(item.get("codigo", "")).strip()
            nome = str(item.get("produto", "")).strip()
            if not codigo or not nome:
                continue
            try:
                valores = (
                    float(item.get("quantidade_real", item.get("quantidade", 0))),
                    float(item.get("custo_unitario_final", item.get("custo_unitario_original", 0))),
                    float(item.get("preco_revenda_unitario", 0)),
                )
                if not all(math.isfinite(v) for v in valores):
                    raise ValueError
            except (TypeError, ValueError, OverflowError) as exc:
                raise HTTPException(422, detail=f"Quantidade, custo ou preço inválido para {codigo}.") from exc
            quantidade, custo, preco = (max(0.0, v) for v in valores)
            fornecedor = str(item.get("fornecedor", "")).strip()
            produto = conn.execute(
                "SELECT * FROM estoque_produtos WHERE codigo = ? AND usuario_id = ?", (codigo, sessao.id)
            ).fetchone()
            if produto:
                conn.execute(
                    """UPDATE estoque_produtos SET custo_unitario = ?, preco_venda = ?, fornecedor_ultimo = ?,
                           arquivado_em = NULL
                       WHERE id = ? AND usuario_id = ?""",
                    (custo or produto["custo_unitario"], preco or produto["preco_venda"],
                     fornecedor or produto["fornecedor_ultimo"], produto["id"], sessao.id),
                )
            else:
                data = agora_utc()
                produto_id = inserir_id(
                    conn,
                    """INSERT INTO estoque_produtos (
                        codigo, produto, unidade, custo_unitario, preco_venda, fornecedor_ultimo,
                        usuario_id, criado_em, atualizado_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (codigo, nome, str(item.get("unidade") or "UN").strip(), custo, preco,
                     fornecedor, sessao.id, data, data),
                )
                produto = {"id": produto_id, "produto": nome, "codigo": codigo, "quantidade_atual": 0}
            registrar_movimento(
                conn, sessao, produto, "ENTRADA", quantidade, novo_saldo(saldo(produto), quantidade),
                "Incorporação de NF-e", documento, ip_cliente(request), acao="INCORPORACAO_ESTOQUE",
            )
            incorporados += 1
    return {
        "message": f"{incorporados} produto(s) incorporado(s) ao estoque com sucesso!",
        "total_incorporados": incorporados,
    }


@router.post("/vendas", status_code=201)
def registrar_venda(req: VendaRequest, request: Request, sessao: Sessao):
    with transacao_loja(sessao.id, escrita=True) as conn:
        autorizar(conn, sessao, ADMIN, "vendedor")
        ator = sessao.usuario
        chave = str(req.chave_confirmacao)
        existente = conn.execute(
            """SELECT id, produto_id, quantidade FROM vendas
               WHERE loja_id = ? AND usuario_id = ? AND chave_confirmacao = ?""",
            (sessao.id, ator["id"], chave),
        ).fetchone()
        if existente:
            if existente["produto_id"] != req.produto_id or existente["quantidade"] != req.quantidade:
                raise HTTPException(409, detail="A confirmação já foi usada para outra venda.")
            return {"id": existente["id"], "message": "Venda já confirmada."}

        produto = produto_da_loja(conn, sessao.id, req.produto_id)
        nova = novo_saldo(saldo(produto), -req.quantidade)
        if nova < 0:
            raise HTTPException(409, detail=f"Saldo insuficiente. Disponível: {saldo(produto)}.")
        venda_id = inserir_id(
            conn,
            """INSERT INTO vendas (
                loja_id, usuario_id, usuario_nome, produto_id, produto_nome, unidade, quantidade,
                preco_unitario, chave_confirmacao, criada_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (sessao.id, ator["id"], ator["nome"], req.produto_id, produto["produto"], produto["unidade"] or "UN",
             req.quantidade, produto["preco_venda"] or 0, chave, agora_utc()),
        )
        registrar_movimento(
            conn, sessao, produto, "SAIDA", req.quantidade, nova, "Venda confirmada", f"Venda #{venda_id}",
            ip_cliente(request), acao="VENDA_CONFIRMADA", venda_id=venda_id,
        )
    return {"id": venda_id, "message": "Venda confirmada."}


@router.get("/vendas")
def listar_vendas(sessao: Sessao, antes_de: int | None = Query(None, ge=1, le=2147483647)):
    with transacao_loja(sessao.id) as conn:
        perfil = autorizar(conn, sessao, ADMIN, "vendedor")
        sql = """SELECT id, usuario_nome, produto_nome, quantidade, unidade, preco_unitario,
                        criada_em, cancelada_em FROM vendas WHERE loja_id = ?"""
        params = [sessao.id]
        if perfil == "vendedor":
            sql += " AND usuario_id = ?"
            params.append(sessao.usuario["id"])
        if antes_de is not None:
            sql += " AND id < ?"
            params.append(antes_de)
        vendas = conn.execute(sql + " ORDER BY id DESC LIMIT 51", params).fetchall()
    return {
        "vendas": [dict(v) for v in vendas[:50]],
        "antes_de": vendas[49]["id"] if len(vendas) > 50 else None,
    }


@router.post("/vendas/{venda_id}/cancelamento")
def cancelar_venda(venda_id: int, req: CancelamentoRequest, request: Request, sessao: Sessao):
    with transacao_loja(sessao.id, escrita=True) as conn:
        autorizar(conn, sessao, ADMIN)
        motivo = req.motivo.strip()
        if not motivo:
            raise HTTPException(422, detail="Informe o motivo do cancelamento.")
        venda = conn.execute(
            "SELECT * FROM vendas WHERE id = ? AND loja_id = ?", (venda_id, sessao.id)
        ).fetchone()
        if not venda:
            raise HTTPException(404, detail="Venda não encontrada.")
        if venda["cancelada_em"]:
            return {"message": "Venda já cancelada."}
        produto = produto_da_loja(conn, sessao.id, venda["produto_id"], incluir_arquivados=True)
        conn.execute("UPDATE vendas SET cancelada_em = ? WHERE id = ?", (agora_utc(), venda_id))
        registrar_movimento(
            conn, sessao, produto, "ENTRADA", venda["quantidade"],
            novo_saldo(saldo(produto), venda["quantidade"]), motivo, f"Venda #{venda_id}",
            ip_cliente(request), acao="VENDA_CANCELADA", venda_id=venda_id,
        )
    return {"message": "Venda cancelada e saldo recomposto."}
