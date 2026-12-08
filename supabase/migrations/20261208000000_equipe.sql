SET search_path TO gestao_produtos, pg_catalog;
CREATE TABLE IF NOT EXISTS equipe (
    membro INTEGER PRIMARY KEY REFERENCES usuarios(id),
    loja INTEGER NOT NULL REFERENCES usuarios(id),
    perfil TEXT NOT NULL CHECK (perfil IN ('vendedor','estoquista')),
    ativo INTEGER NOT NULL DEFAULT 0 CHECK (ativo IN (0,1)),
    CHECK (membro <> loja)
);
