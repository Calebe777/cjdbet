-- ============================================================
-- BET REGIONAL - Schema do Banco de Dados
-- Arquivo: db/init.sql
-- Executado automaticamente na primeira vez que o Postgres sobe
-- ============================================================

-- Extensões úteis
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ------------------------------------------------------------
-- USUÁRIOS
-- ------------------------------------------------------------
CREATE TABLE usuarios (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  nome          VARCHAR(100) NOT NULL,
  cpf           VARCHAR(11) UNIQUE NOT NULL,        -- KYC obrigatório
  email         VARCHAR(150) UNIQUE NOT NULL,
  telefone      VARCHAR(20),
  data_nasc     DATE NOT NULL,                       -- Verificação 18+
  kyc_status    VARCHAR(20) DEFAULT 'pendente',      -- pendente | aprovado | rejeitado
  ativo         BOOLEAN DEFAULT true,
  autoexcluido  BOOLEAN DEFAULT false,               -- Lei 14.790: autoexclusão
  criado_em     TIMESTAMPTZ DEFAULT NOW(),
  CONSTRAINT idade_minima CHECK (
    EXTRACT(YEAR FROM AGE(data_nasc)) >= 18          -- Bloqueia menores de 18
  )
);

-- ------------------------------------------------------------
-- LEDGER (Livro-razão) — NUNCA atualize saldo direto!
-- Cada linha é uma transação imutável.
-- Saldo = SUM(valor) WHERE usuario_id = X
-- ------------------------------------------------------------
CREATE TABLE ledger (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  usuario_id    UUID NOT NULL REFERENCES usuarios(id),
  valor         DECIMAL(15,2) NOT NULL,              -- Positivo = crédito, Negativo = débito
  tipo          VARCHAR(30) NOT NULL,                -- deposito | saque | aposta | premio | estorno
  referencia_id UUID,                                -- ID da aposta ou pagamento relacionado
  descricao     TEXT,
  criado_em     TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_ledger_usuario ON ledger(usuario_id);
CREATE INDEX idx_ledger_tipo ON ledger(tipo);

-- View para consultar saldo rapidamente
CREATE VIEW saldo_usuarios AS
  SELECT usuario_id, SUM(valor) AS saldo
  FROM ledger
  GROUP BY usuario_id;

-- ------------------------------------------------------------
-- EVENTOS ESPORTIVOS
-- ------------------------------------------------------------
CREATE TABLE eventos (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  nome          VARCHAR(200) NOT NULL,               -- Ex: "Flamengo x Vasco"
  esporte       VARCHAR(50) NOT NULL,                -- futebol | basquete | etc
  inicio_em     TIMESTAMPTZ NOT NULL,
  status        VARCHAR(20) DEFAULT 'agendado',      -- agendado | ao_vivo | encerrado | cancelado
  resultado     JSONB,                               -- Resultado final em JSON
  criado_em     TIMESTAMPTZ DEFAULT NOW()
);

-- ------------------------------------------------------------
-- MERCADOS E ODDS
-- ------------------------------------------------------------
CREATE TABLE mercados (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  evento_id     UUID NOT NULL REFERENCES eventos(id),
  nome          VARCHAR(100) NOT NULL,               -- Ex: "Resultado Final", "Primeiro a Marcar"
  tipo          VARCHAR(50) NOT NULL,                -- vencedor | placar | handicap | etc
  status        VARCHAR(20) DEFAULT 'aberto',
  criado_em     TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE odds (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  mercado_id    UUID NOT NULL REFERENCES mercados(id),
  opcao         VARCHAR(100) NOT NULL,               -- Ex: "Flamengo", "Empate", "Vasco"
  valor         DECIMAL(8,2) NOT NULL,               -- Ex: 1.85
  ativa         BOOLEAN DEFAULT true,
  atualizado_em TIMESTAMPTZ DEFAULT NOW()
);

-- ------------------------------------------------------------
-- APOSTAS (TICKETS)
-- ------------------------------------------------------------
CREATE TABLE apostas (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  usuario_id    UUID NOT NULL REFERENCES usuarios(id),
  odd_id        UUID NOT NULL REFERENCES odds(id),
  valor         DECIMAL(15,2) NOT NULL,              -- Valor apostado
  odd_momento   DECIMAL(8,2) NOT NULL,               -- Odd no momento da aposta (imutável)
  premio_potencial DECIMAL(15,2) NOT NULL,           -- valor * odd_momento
  status        VARCHAR(20) DEFAULT 'pendente',      -- pendente | ganha | perdida | cancelada
  criado_em     TIMESTAMPTZ DEFAULT NOW(),
  resolvida_em  TIMESTAMPTZ,
  CONSTRAINT aposta_minima CHECK (valor >= 1.00),   -- Aposta mínima R$1
  CONSTRAINT aposta_maxima CHECK (valor <= 50000.00) -- Aposta máxima R$50k
);

CREATE INDEX idx_apostas_usuario ON apostas(usuario_id);
CREATE INDEX idx_apostas_status ON apostas(status);

-- ------------------------------------------------------------
-- PAGAMENTOS PIX
-- ------------------------------------------------------------
CREATE TABLE pagamentos (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  usuario_id    UUID NOT NULL REFERENCES usuarios(id),
  tipo          VARCHAR(20) NOT NULL,                -- deposito | saque
  valor         DECIMAL(15,2) NOT NULL,
  status        VARCHAR(20) DEFAULT 'pendente',      -- pendente | aprovado | rejeitado
  txid          VARCHAR(100),                        -- ID da transação PIX
  chave_pix     VARCHAR(150),
  provider      VARCHAR(50),                         -- celcoin | pagbrasil
  criado_em     TIMESTAMPTZ DEFAULT NOW(),
  processado_em TIMESTAMPTZ
);

-- ------------------------------------------------------------
-- AUDITORIA COAF (Relatórios de transações suspeitas)
-- Obrigatório pela Lei 14.790/2023
-- ------------------------------------------------------------
CREATE TABLE auditoria_coaf (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  usuario_id    UUID NOT NULL REFERENCES usuarios(id),
  tipo_alerta   VARCHAR(50) NOT NULL,                -- valor_alto | frequencia | padrao_suspeito
  valor_total   DECIMAL(15,2),
  descricao     TEXT,
  reportado     BOOLEAN DEFAULT false,               -- Se já foi enviado ao COAF
  criado_em     TIMESTAMPTZ DEFAULT NOW()
);

-- Trigger: Gera alerta COAF para depósitos acima de R$10.000
CREATE OR REPLACE FUNCTION verifica_coaf()
RETURNS TRIGGER AS $$
BEGIN
  IF NEW.tipo = 'deposito' AND NEW.valor >= 10000 THEN
    INSERT INTO auditoria_coaf (usuario_id, tipo_alerta, valor_total, descricao)
    VALUES (NEW.usuario_id, 'valor_alto', NEW.valor, 
            'Depósito acima de R$10.000 via ' || NEW.provider);
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trigger_coaf
  AFTER INSERT ON pagamentos
  FOR EACH ROW EXECUTE FUNCTION verifica_coaf();
