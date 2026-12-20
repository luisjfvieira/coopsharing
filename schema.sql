PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS membros (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    numero_cooperante TEXT,
    is_admin INTEGER NOT NULL DEFAULT 0,
    criado_em TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS bens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proprietario_id INTEGER NOT NULL REFERENCES membros(id),
    titulo TEXT NOT NULL,
    descricao TEXT NOT NULL DEFAULT '',
    categoria TEXT NOT NULL,
    preco_dia_cents INTEGER NOT NULL CHECK (preco_dia_cents > 0),
    localizacao TEXT NOT NULL DEFAULT '',
    foto_url TEXT NOT NULL DEFAULT '',
    -- percentagem para a cooperativa escolhida pelo proprietário (pontos base: 800 = 8%).
    -- Nunca abaixo do mínimo da categoria; pode ir até 10000 (100%).
    taxa_bp INTEGER NOT NULL CHECK (taxa_bp BETWEEN 0 AND 10000),
    ativo INTEGER NOT NULL DEFAULT 1,
    criado_em TEXT NOT NULL DEFAULT (datetime('now'))
);

-- estado: pendente | aceite | recusada | cancelada | concluida
CREATE TABLE IF NOT EXISTS reservas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bem_id INTEGER NOT NULL REFERENCES bens(id),
    locatario_id INTEGER NOT NULL REFERENCES membros(id),
    data_inicio TEXT NOT NULL,
    data_fim TEXT NOT NULL,
    dias INTEGER NOT NULL,
    preco_dia_cents INTEGER NOT NULL,
    total_cents INTEGER NOT NULL,
    taxa_bp INTEGER NOT NULL,          -- taxa da cooperativa em pontos base (800 = 8%), fixada no momento do pedido
    parte_cooperativa_cents INTEGER NOT NULL,
    parte_proprietario_cents INTEGER NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendente',
    mensagem TEXT NOT NULL DEFAULT '',
    criado_em TEXT NOT NULL DEFAULT (datetime('now')),
    atualizado_em TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Conta corrente: cada linha é um movimento. membro_id NULL = conta da cooperativa.
CREATE TABLE IF NOT EXISTS movimentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    membro_id INTEGER REFERENCES membros(id),
    reserva_id INTEGER REFERENCES reservas(id),
    valor_cents INTEGER NOT NULL,
    descricao TEXT NOT NULL,
    criado_em TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Categorias e respetiva taxa mínima para a cooperativa, definida pela administração.
CREATE TABLE IF NOT EXISTS categorias (
    nome TEXT PRIMARY KEY,
    taxa_min_bp INTEGER NOT NULL CHECK (taxa_min_bp BETWEEN 0 AND 10000),
    ordem INTEGER NOT NULL DEFAULT 0
);

INSERT OR IGNORE INTO categorias (nome, taxa_min_bp, ordem) VALUES
    ('Mobilidade (bicicletas, carros, reboques)', 800, 1),
    ('Ferramentas', 800, 2),
    ('Casa e jardim', 800, 3),
    ('Eventos e som', 800, 4),
    ('Desporto e campismo', 800, 5),
    ('Crianças', 800, 6),
    ('Outros', 800, 7);
