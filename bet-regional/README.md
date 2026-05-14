# BET Regional — Plataforma de Apostas

Protótipo completo com 18 containers Docker para uma plataforma
de apostas esportivas para o interior do Brasil.

---

## Pré-requisitos

Instale antes de tudo:

- **Docker Desktop**: https://www.docker.com/products/docker-desktop/
- **Docker Compose**: já vem junto com o Docker Desktop

Mínimo de hardware recomendado para rodar tudo local:
- 8 GB de RAM
- 20 GB de espaço em disco
- CPU com 4 núcleos

---

## Estrutura do projeto

```
bet-regional/
├── docker-compose.yml        ← Orquestra os 18 containers
├── gateway/
│   └── kong.yml              ← Rotas do API Gateway
├── db/
│   └── init.sql              ← Schema do banco (cria tabelas automaticamente)
├── monitoring/
│   └── prometheus.yml        ← Configuração de métricas
├── services/
│   ├── auth/                 ← Seu código do Auth Service (Node.js)
│   ├── betting/              ← Seu código do Betting Engine
│   ├── odds/                 ← Seu código do Odds Engine
│   ├── wallet/               ← Seu código do Wallet Service
│   ├── payment/              ← Seu código do Payment Service
│   ├── risk/                 ← Seu código do Risk Engine
│   ├── notification/         ← Seu código do Notification Service
│   ├── reports/              ← Seu código do Reports Service
│   └── whatsapp/             ← Seu código do WhatsApp Bot
└── frontend/                 ← Seu código do Frontend (Next.js)
```

---

## Como subir

### 1. Suba apenas a infraestrutura primeiro (bancos + kafka)

```bash
docker compose up -d postgres redis mongo zookeeper kafka
```

Aguarde 30 segundos para tudo inicializar.

### 2. Verifique se o Postgres está pronto

```bash
docker compose logs postgres
# Deve aparecer: "database system is ready to accept connections"
```

### 3. Suba o restante

```bash
docker compose up -d
```

### 4. Verifique se tudo está rodando

```bash
docker compose ps
```

Todos os serviços devem aparecer com status `Up`.

---

## Portas de acesso

| Serviço         | URL                          | Para quê                    |
|-----------------|------------------------------|-----------------------------|
| Frontend        | http://localhost:3000        | Site do apostador           |
| API Gateway     | http://localhost:8000        | Entrada de todas as APIs    |
| Gateway Admin   | http://localhost:8001        | Painel admin do Kong        |
| Grafana         | http://localhost:3010        | Dashboard de métricas       |
| Prometheus      | http://localhost:9090        | Métricas brutas             |
| Auth Service    | http://localhost:3001        | Login/cadastro direto       |
| Betting Engine  | http://localhost:3002        | Apostas direto              |
| Odds Engine     | http://localhost:3003        | Odds direto                 |
| Wallet Service  | http://localhost:3004        | Carteira direto             |
| Payment Service | http://localhost:3005        | Pagamentos direto           |
| PostgreSQL      | localhost:5432               | Banco principal             |
| Redis           | localhost:6379               | Cache                       |
| MongoDB         | localhost:27017              | Logs                        |
| Kafka           | localhost:9092               | Mensageria                  |

> Em produção, APENAS a porta 8000 (Gateway) e 3000 (Frontend)
> ficam expostas. Todas as outras são internas.

---

## Exemplos de requisição via Gateway

### Cadastrar usuário
```bash
curl -X POST http://localhost:8000/auth/cadastro \
  -H "Content-Type: application/json" \
  -d '{
    "nome": "João da Silva",
    "cpf": "12345678901",
    "email": "joao@email.com",
    "senha": "Senha@123",
    "data_nasc": "1990-05-15"
  }'
```

### Fazer login (retorna JWT)
```bash
curl -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "joao@email.com", "senha": "Senha@123"}'
```

### Ver odds (sem precisar de login)
```bash
curl http://localhost:8000/odds/jogos
```

### Fazer uma aposta (precisa do JWT do login)
```bash
curl -X POST http://localhost:8000/apostas \
  -H "Authorization: Bearer SEU_JWT_AQUI" \
  -H "Content-Type: application/json" \
  -d '{"odd_id": "uuid-da-odd", "valor": 10.00}'
```

### Consultar saldo
```bash
curl http://localhost:8000/carteira/saldo \
  -H "Authorization: Bearer SEU_JWT_AQUI"
```

### Depositar via PIX
```bash
curl -X POST http://localhost:8000/pagamentos/deposito \
  -H "Authorization: Bearer SEU_JWT_AQUI" \
  -H "Content-Type: application/json" \
  -d '{"valor": 100.00}'
```

---

## Fluxo de uma aposta (o que acontece por baixo)

```
Cliente → Gateway (valida JWT, rate limit)
       → Betting Engine (valida odd ainda válida)
       → Wallet Service (bloqueia saldo atomicamente no Redis)
       → Postgres (grava aposta + ledger em transação ACID)
       → Kafka (publica evento "aposta_criada")
       → Notification Service (consome evento, manda SMS/WhatsApp)
       → Risk Engine (consome evento, analisa padrão de fraude)
```

Tudo isso em menos de 200ms.

---

## Variáveis que você PRECISA trocar antes de ir ao ar

No `docker-compose.yml`, substitua:

| Variável              | Por quê trocar                              |
|-----------------------|---------------------------------------------|
| `JWT_SECRET`          | Qualquer um com o secret pode fazer tokens  |
| `POSTGRES_PASSWORD`   | Senha padrão é conhecida                    |
| `PIX_PROVIDER_KEY`    | Chave real da Celcoin ou PagBrasil          |
| `TWILIO_TOKEN`        | Chave real para SMS                         |
| `WHATSAPP_TOKEN`      | Token real da Meta Business API             |
| `ODDS_PROVIDER_KEY`   | Chave real do SportRadar                    |

---

## Parar tudo

```bash
docker compose down
```

Para parar E apagar os dados (banco, cache):
```bash
docker compose down -v
```

---

## Licença

Protótipo educacional. Não use em produção sem auditoria de segurança
e licença da SPA (Secretaria de Prêmios e Apostas — Ministério da Fazenda).
