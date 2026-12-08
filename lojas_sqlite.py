"""Local installation upgrade for the shared-store tables."""

from contextlib import closing

import security


def migrar_lojas_sqlite(db_path: str) -> None:
    with closing(security.get_db_connection(db_path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")

        # Keep this upgrade atomic so backfilled audit rows are inserted only once.
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'lojas'").fetchone():
            return

        comandos = (
            # SQLite previously keyed invoices globally, allowing another account to replace one.
            "ALTER TABLE historico_nfe RENAME TO historico_nfe_anterior",
            """CREATE TABLE historico_nfe (
                chave_acesso TEXT NOT NULL, numero TEXT, serie TEXT, data_emissao TEXT,
                fornecedor TEXT, cnpj_emit TEXT, valor_total REAL, arquivo_original TEXT,
                arquivo_salvo TEXT, data_importacao TEXT, usuario_id INTEGER,
                configuracao_precificacao TEXT, PRIMARY KEY (usuario_id, chave_acesso)
            )""",
            """INSERT INTO historico_nfe (
                chave_acesso, numero, serie, data_emissao, fornecedor, cnpj_emit, valor_total,
                arquivo_original, arquivo_salvo, data_importacao, usuario_id, configuracao_precificacao
            ) SELECT chave_acesso, numero, serie, data_emissao, fornecedor, cnpj_emit, valor_total,
                arquivo_original, arquivo_salvo, data_importacao, usuario_id, configuracao_precificacao
            FROM historico_nfe_anterior""",
            "DROP TABLE historico_nfe_anterior",
            "CREATE INDEX idx_nfe_usuario ON historico_nfe(usuario_id)",
            """CREATE TABLE lojas (id INTEGER PRIMARY KEY REFERENCES usuarios(id))""",
            "INSERT INTO lojas (id) SELECT id FROM usuarios",
            """CREATE TRIGGER usuarios_criar_loja AFTER INSERT ON usuarios
               BEGIN INSERT INTO lojas (id) VALUES (NEW.id); END""",
            """CREATE TABLE loja_membros (
                loja_id INTEGER NOT NULL REFERENCES lojas(id),
                usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
                perfil TEXT NOT NULL CHECK (perfil IN ('vendedor', 'estoquista')),
                PRIMARY KEY (loja_id, usuario_id),
                CHECK (loja_id <> usuario_id)
            )""",
            "CREATE INDEX idx_loja_membros_usuario ON loja_membros(usuario_id)",
            """CREATE TABLE loja_convites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                loja_id INTEGER NOT NULL REFERENCES lojas(id),
                email TEXT NOT NULL,
                perfil TEXT NOT NULL CHECK (perfil IN ('vendedor', 'estoquista')),
                estado TEXT NOT NULL DEFAULT 'pendente'
                    CHECK (estado IN ('pendente', 'aceito', 'recusado', 'cancelado')),
                codigo_hash TEXT NOT NULL,
                criado_em TEXT NOT NULL
            )""",
            """CREATE UNIQUE INDEX idx_loja_convite_pendente ON loja_convites(loja_id, email)
               WHERE estado = 'pendente'""",
            "CREATE INDEX idx_loja_convite_email ON loja_convites(email) WHERE estado = 'pendente'",
            """CREATE TABLE vendas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                loja_id INTEGER NOT NULL REFERENCES lojas(id),
                usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
                usuario_nome TEXT NOT NULL,
                produto_id INTEGER NOT NULL,
                produto_nome TEXT NOT NULL,
                unidade TEXT NOT NULL,
                quantidade REAL NOT NULL CHECK (quantidade > 0 AND quantidade <= 10000000),
                preco_unitario REAL NOT NULL,
                chave_confirmacao TEXT NOT NULL,
                criada_em TEXT NOT NULL,
                cancelada_em TEXT,
                UNIQUE (loja_id, usuario_id, chave_confirmacao)
            )""",
            "CREATE INDEX idx_vendas_loja ON vendas(loja_id, id DESC)",
            "ALTER TABLE estoque_produtos ADD COLUMN arquivado_em TEXT",
            "ALTER TABLE estoque_movimentacoes ADD COLUMN loja_id INTEGER REFERENCES lojas(id)",
            "ALTER TABLE estoque_movimentacoes ADD COLUMN produto_nome TEXT",
            "ALTER TABLE estoque_movimentacoes ADD COLUMN venda_id INTEGER REFERENCES vendas(id)",
            """UPDATE estoque_movimentacoes AS m
               SET loja_id = (SELECT l.id FROM lojas l WHERE l.id = m.usuario_id),
                   produto_nome = (SELECT p.produto FROM estoque_produtos p
                                   WHERE p.id = m.produto_id AND p.usuario_id = m.usuario_id)""",
            "CREATE INDEX idx_mov_loja_produto ON estoque_movimentacoes(loja_id, produto_id, id DESC)",
            "ALTER TABLE trilha_auditoria ADD COLUMN loja_id INTEGER REFERENCES lojas(id)",
            "ALTER TABLE trilha_auditoria ADD COLUMN ocorrido_em TEXT",
            "ALTER TABLE trilha_auditoria ADD COLUMN produto_id INTEGER",
            "ALTER TABLE trilha_auditoria ADD COLUMN produto_nome TEXT",
            "ALTER TABLE trilha_auditoria ADD COLUMN quantidade_anterior REAL",
            "ALTER TABLE trilha_auditoria ADD COLUMN quantidade_nova REAL",
            "ALTER TABLE trilha_auditoria ADD COLUMN motivo TEXT",
            "ALTER TABLE trilha_auditoria ADD COLUMN venda_id INTEGER REFERENCES vendas(id)",
            "ALTER TABLE trilha_auditoria ADD COLUMN alvo_usuario_id INTEGER REFERENCES usuarios(id)",
            """UPDATE trilha_auditoria AS a
               SET loja_id = (SELECT l.id FROM lojas l WHERE l.id = a.usuario_id),
                   ocorrido_em = CASE WHEN length(data_hora) = 19 AND substr(data_hora, 3, 1) = '/'
                       THEN substr(data_hora, 7, 4) || '-' || substr(data_hora, 4, 2) || '-' ||
                            substr(data_hora, 1, 2) || 'T' || substr(data_hora, 12, 8) END""",
            """INSERT INTO trilha_auditoria (
                loja_id, usuario_id, usuario_nome, acao, detalhes, data_hora, ocorrido_em,
                produto_id, produto_nome, quantidade_anterior, quantidade_nova, motivo
            )
            SELECT loja_id, usuario_id, usuario_nome, 'MOVIMENTACAO_' || tipo,
                'Movimentação anterior da loja · ' || COALESCE(NULLIF(documento_ref, ''), codigo), data_hora,
                CASE WHEN length(data_hora) = 19 AND substr(data_hora, 3, 1) = '/'
                    THEN substr(data_hora, 7, 4) || '-' || substr(data_hora, 4, 2) || '-' ||
                         substr(data_hora, 1, 2) || 'T' || substr(data_hora, 12, 8) END,
                produto_id, COALESCE(produto_nome, codigo), quantidade_anterior, quantidade_nova, motivo
            FROM estoque_movimentacoes WHERE loja_id IS NOT NULL""",
            "CREATE INDEX idx_auditoria_loja ON trilha_auditoria(loja_id, id DESC)",
            "CREATE INDEX idx_auditoria_loja_data ON trilha_auditoria(loja_id, ocorrido_em)",
            "CREATE INDEX idx_auditoria_loja_produto ON trilha_auditoria(loja_id, produto_id)",
        )
        for comando in comandos:
            conn.execute(comando)
