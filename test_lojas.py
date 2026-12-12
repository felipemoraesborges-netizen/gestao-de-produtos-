"""Integration tests for store membership, stock and the append-only audit history."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

import auth
import security
import server


class TestLojas(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        if security.USE_POSTGRES:
            host = urlsplit(os.environ["DATABASE_URL"]).hostname
            if host not in ("localhost", "127.0.0.1", "::1") or os.getenv("GESTAO_TESTAR_POSTGRES") != "1":
                self.skipTest("PostgreSQL exige um banco de teste local e GESTAO_TESTAR_POSTGRES=1.")
            return
        pasta = self.enterContext(TemporaryDirectory())
        self.db_path = str(Path(pasta) / "lojas.db")
        conectar = security.get_db_connection
        self.enterContext(patch.object(security, "get_db_connection", lambda *_: conectar(self.db_path)))
        self.enterContext(patch.object(server, "DB_PATH", self.db_path))
        self.enterContext(patch.object(server, "PASTA_XMLS_PROCESSADOS", pasta))

    def chamada(self, metodo, caminho, status, headers=None, **kwargs):
        resposta = self.client.request(metodo, "/api" + caminho, headers=headers, **kwargs)
        self.assertEqual(resposta.status_code, status, resposta.text)
        return resposta.json()

    def conta(self, usuario, nome):
        email = f"{usuario}@example.com"
        senha = "SenhaSegura!731"
        self.chamada("POST", "/auth/register", 200, json={
            "nome": nome, "usuario": usuario, "email": email, "senha": senha, "empresa": f"Loja {nome}",
        })
        resposta = self.chamada("POST", "/auth/login", 200, json={"identificador": usuario, "senha": senha})
        return resposta["user"]["id"], {"Authorization": f"Bearer {resposta['access_token']}"}, email

    def test_fluxo_completo_da_equipe(self):
        server.inicializar_banco()
        loja, admin, _ = self.conta("dona", "Dona")
        vendedor_id, vendedor, email_v = self.conta("vendedor", "Vendedor")
        _, estoquista, email_e = self.conta("estoquista", "Estoquista")
        outra_loja, outra, email_o = self.conta("outra", "Outra")
        def na_loja(conta):
            return {**conta, "X-Loja-Id": str(loja)}

        vendendo, conferindo = na_loja(vendedor), na_loja(estoquista)
        pessoal = self.chamada("POST", "/estoque/item", 200, vendedor, json={
            "codigo": "SKU", "produto": "Mercadoria pessoal", "quantidade_atual": 20,
        })
        produto = self.chamada("POST", "/estoque/item", 200, admin, json={
            "codigo": "SKU", "produto": "Mercadoria da loja", "quantidade_atual": 10, "preco_venda": 14.5,
        })
        produto_id = produto["id"]

        def convidar(email, perfil, conta):
            criado = self.chamada("POST", "/lojas/convites", 201, admin, json={"email": email, "perfil": perfil})
            contexto = self.chamada("GET", "/lojas", 200, conta)
            convite = next(c for c in contexto["convites"] if c["loja_id"] == loja)
            self.assertEqual(convite["loja"], "Loja Dona")
            return f"/lojas/convites/{convite['id']}/resposta", criado["codigo"], convite["id"]

        convite_v, codigo, _ = convidar(email_v, "vendedor", vendedor)
        self.chamada("GET", "/estoque", 403, vendendo)
        self.chamada("PUT", convite_v, 404, outra, json={"aceitar": True, "codigo": codigo})
        self.chamada("PUT", convite_v, 400, vendedor, json={"aceitar": True, "codigo": "incorreto"})
        self.chamada("PUT", convite_v, 200, vendedor, json={"aceitar": True, "codigo": codigo})
        convite_e, codigo, _ = convidar(email_e, "estoquista", estoquista)
        self.chamada("PUT", convite_e, 200, estoquista, json={"aceitar": True, "codigo": codigo})

        convite_o, _, _ = convidar(email_o, "vendedor", outra)
        self.chamada("PUT", convite_o, 200, outra, json={"aceitar": False})
        convite_o, codigo, pendente = convidar(email_o, "vendedor", outra)
        self.chamada("DELETE", f"/lojas/convites/{pendente}", 200, admin)
        self.chamada("PUT", convite_o, 404, outra, json={"aceitar": True, "codigo": codigo})
        self.chamada("GET", "/estoque", 403, na_loja(outra))
        self.chamada("GET", "/estoque/movimentacoes", 403, na_loja(outra))
        self.chamada("GET", "/vendas", 403, na_loja(outra))
        self.chamada("GET", "/auditoria", 403, na_loja(outra))
        self.chamada("DELETE", f"/estoque/{produto_id}", 403, na_loja(outra))
        self.chamada("DELETE", f"/estoque/{produto_id}", 404, {**outra, "X-Loja-Id": str(outra_loja)})
        self.chamada("PUT", f"/lojas/equipe/{loja}", 404, admin, json={"perfil": "vendedor"})
        self.chamada("GET", "/lojas/equipe", 403, vendendo)
        self.chamada("GET", "/auditoria/filtros", 403, conferindo)
        self.chamada("GET", "/relatorios/desempenho", 403, vendendo)
        self.chamada("POST", "/estoque/item", 403, vendendo, json={
            "id": produto_id, "codigo": "NOVO", "produto": "Mudança indevida",
        })

        def movimento(tipo, qtd, motivo=""):
            return {"produto_id": produto_id, "tipo": tipo, "quantidade": qtd, "motivo": motivo}

        self.chamada("POST", "/estoque/movimentar", 403, vendendo, json=movimento("ENTRADA", 3))
        self.chamada("POST", "/estoque/movimentar", 403, conferindo, json=movimento("SAIDA", 3))
        self.chamada("POST", "/estoque/movimentar", 422, conferindo, json=movimento("AJUSTE", 0, "  "))
        self.chamada("POST", "/estoque/movimentar", 422, conferindo, json=movimento("CONFERENCIA", 8))
        self.chamada("POST", "/estoque/movimentar", 200, conferindo, json=movimento("CONFERENCIA", 10))
        self.chamada("POST", "/estoque/movimentar", 200, conferindo, json=movimento("ENTRADA", 2))
        self.chamada("POST", "/estoque/movimentar", 200, conferindo, json=movimento("AJUSTE", 10, "Duas avarias"))

        for sessao in (admin, vendendo, conferindo):
            item, = self.chamada("GET", "/estoque", 200, sessao)["produtos"]
            self.assertEqual((item["id"], item["quantidade_atual"]), (produto_id, 10))
        item, = self.chamada("GET", "/estoque", 200, vendedor)["produtos"]
        self.assertEqual((item["id"], item["quantidade_atual"]), (pessoal["id"], 20))

        def venda(qtd):
            return {"produto_id": produto_id, "quantidade": qtd, "chave_confirmacao": str(uuid4())}

        self.chamada("POST", "/vendas", 403, conferindo, json=venda(1))
        self.chamada("POST", "/vendas", 403, na_loja(outra), json=venda(1))
        self.chamada("POST", "/vendas", 404, vendendo, json={**venda(1), "produto_id": pessoal["id"]})

        def simultaneas(pedidos):
            barreira = Barrier(len(pedidos), timeout=5)

            def confirmar(autenticacao, dados):
                barreira.wait()
                return self.client.post("/api/vendas", headers=autenticacao, json=dados)
            with ThreadPoolExecutor(max_workers=len(pedidos)) as executor:
                operacoes = [executor.submit(confirmar, sessao, dados) for sessao, dados in pedidos]
                return [operacao.result(timeout=10) for operacao in operacoes]

        pedido = venda(2)
        respostas = simultaneas([(vendendo, pedido), (vendendo, pedido)])
        self.assertEqual([r.status_code for r in respostas], [201, 201])
        venda_id = respostas[0].json()["id"]
        self.assertEqual(respostas[1].json()["id"], venda_id)
        self.chamada("POST", "/vendas", 409, vendendo, json={**pedido, "quantidade": 1})

        respostas = simultaneas([(vendendo, venda(2)), (admin, venda(3))])
        self.assertEqual([r.status_code for r in respostas], [201, 201])
        respostas = simultaneas([(vendendo, venda(3)), (admin, venda(3))])
        self.assertEqual(sorted(r.status_code for r in respostas), [201, 409])
        for sessao in (admin, vendendo, conferindo):
            item, = self.chamada("GET", "/estoque", 200, sessao)["produtos"]
            self.assertEqual(item["quantidade_atual"], 0)

        self.chamada("POST", f"/vendas/{venda_id}/cancelamento", 403, vendendo, json={"motivo": "Correção"})
        for _ in range(2):
            self.chamada("POST", f"/vendas/{venda_id}/cancelamento", 200, admin, json={"motivo": "Correção"})
        with patch("estoque_loja.registrar_evento", side_effect=RuntimeError("auditoria indisponível no teste")):
            self.chamada("POST", "/estoque/movimentar", 500, conferindo, json=movimento("ENTRADA", 9))
            self.chamada("POST", "/vendas", 500, vendendo, json=venda(1))
        item, = self.chamada("GET", "/estoque", 200, admin)["produtos"]
        self.assertEqual(item["quantidade_atual"], 2)
        vendas = self.chamada("GET", "/vendas", 200, admin)["vendas"]
        self.assertEqual(len(vendas), 4)
        movimentos = self.chamada("GET", f"/estoque/movimentacoes?produto_id={produto_id}", 200, admin)["movimentacoes"]
        registros = [m for m in movimentos if m["venda_id"] == venda_id]
        self.assertCountEqual([(m["tipo"], m["quantidade"]) for m in registros], [("SAIDA", 2), ("ENTRADA", 2)])

        edital = f"/lojas/equipe/{vendedor_id}"
        self.chamada("PUT", edital, 200, admin, json={"perfil": "estoquista"})
        self.chamada("POST", "/vendas", 403, vendendo, json=venda(1))
        self.chamada("DELETE", edital, 200, admin)
        self.chamada("GET", "/estoque", 403, vendendo)
        self.chamada("POST", "/estoque/movimentar", 403, vendendo, json=movimento("ENTRADA", 1))
        self.chamada("GET", "/estoque", 200, vendedor)
        self.chamada("DELETE", f"/estoque/{produto_id}", 200, admin)

        hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
        consulta = self.chamada("GET", "/auditoria", 200, admin, params={
            "funcionario_id": vendedor_id, "produto_id": produto_id, "tipo": "VENDA_CONFIRMADA",
            "inicio": hoje, "fim": hoje, "limit": 1,
        })
        self.assertGreaterEqual(consulta["total"], 2)
        registro, = consulta["logs"]
        self.assertEqual(registro["usuario_id"], vendedor_id)
        self.assertEqual(registro["usuario_nome"], "Vendedor")
        self.assertEqual(registro["produto_nome"], "Mercadoria da loja")
        self.assertIn(registro["quantidade_anterior"] - registro["quantidade_nova"], (2, 3))
        self.assertTrue(registro["data_hora"].endswith("Z"))
        opcoes = self.chamada("GET", "/auditoria/filtros", 200, admin)
        self.assertIn("MEMBRO_REMOVIDO", opcoes["acoes"])
        self.assertIn("CONVITE_RECUSADO", opcoes["acoes"])
        self.assertIn("CONVITE_CANCELADO", opcoes["acoes"])
        self.assertIn("PERFIL_ALTERADO", opcoes["acoes"])
        self.assertIn({"id": vendedor_id, "nome": "Vendedor"}, opcoes["funcionarios"])
        venda_ativa = next(v for v in vendas if not v["cancelada_em"])
        self.chamada("POST", f"/vendas/{venda_ativa['id']}/cancelamento", 200, admin, json={
            "motivo": "Correção após arquivamento",
        })
        self.assertEqual(self.chamada("GET", "/estoque", 200, admin)["produtos"], [])
        reativado = self.chamada("POST", "/estoque/item", 200, admin, json={
            "codigo": "SKU", "produto": "Mercadoria da loja",
        })
        self.assertEqual(reativado["id"], produto_id)
        item, = self.chamada("GET", "/estoque", 200, admin)["produtos"]
        self.assertEqual(item["quantidade_atual"], venda_ativa["quantidade"])

    def test_migracao_preserva_dados_pessoais(self):
        if security.USE_POSTGRES:
            self.skipTest("Migração local do SQLite.")
        with patch.object(server, "migrar_lojas_sqlite"):
            server.inicializar_banco()
        senha = "SenhaSegura!731"
        sucesso, erro = auth.cadastrar_usuario("legado", "Loja antiga", "legado@example.com", senha, db_path=self.db_path)
        self.assertTrue(sucesso, erro)
        with closing(security.get_db_connection()) as conn, conn:
            conn.execute("""INSERT INTO historico_nfe (
                chave_acesso, numero, usuario_id, configuracao_precificacao
            ) VALUES ('chave', '28', 1, '{}')""")
            conn.execute("""INSERT INTO estoque_produtos (
                id, codigo, produto, quantidade_atual, usuario_id, criado_em, atualizado_em
            ) VALUES (23, 'PEN', 'Caneta', 9, 1, '', '')""")
            conn.execute("""INSERT INTO estoque_movimentacoes (
                produto_id, codigo, tipo, quantidade, quantidade_anterior, quantidade_nova,
                motivo, usuario_id, usuario_nome, data_hora
            ) VALUES (23, 'PEN', 'AJUSTE', 9, 7, 9, 'Conferência antiga', 1, 'Loja antiga', '17/11/2026 09:01:28')""")
        server.inicializar_banco()
        server.inicializar_banco()
        login = self.chamada("POST", "/auth/login", 200, json={"identificador": "legado", "senha": senha})
        headers = {"Authorization": f"Bearer {login['access_token']}"}
        segunda_id, segunda, _ = self.conta("segunda", "Segunda loja")
        with closing(security.get_db_connection()) as conn, conn:
            conn.execute("INSERT INTO historico_nfe (chave_acesso, numero, usuario_id) VALUES ('chave', '29', ?)", (segunda_id,))
            notas = conn.execute("SELECT usuario_id, numero, configuracao_precificacao FROM historico_nfe ORDER BY usuario_id").fetchall()
        self.assertEqual([tuple(nota) for nota in notas], [(1, "28", "{}"), (segunda_id, "29", None)])
        item, = self.chamada("GET", "/estoque", 200, headers)["produtos"]
        self.assertEqual((item["id"], item["quantidade_atual"]), (23, 9))
        self.assertEqual(self.chamada("GET", "/estoque", 200, segunda)["produtos"], [])
        resultado = self.chamada("GET", "/auditoria", 200, headers, params={"inicio": "2026-11-17", "fim": "2026-11-17", "produto_id": 23})
        mov, = resultado["logs"]
        self.assertEqual((mov["usuario_id"], mov["quantidade_anterior"], mov["quantidade_nova"]), (1, 7, 9))
        self.assertEqual(mov["motivo"], "Conferência antiga")


if __name__ == "__main__":
    unittest.main()
