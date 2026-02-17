# Guia de Configuração do Banco de Dados

## Índice
1. [PostgreSQL Local](#postgresql-local)
2. [PostgreSQL Existente](#postgresql-existente)
3. [Supabase (Cloud)](#supabase-cloud)
4. [Schema e Tabelas](#schema-e-tabelas)
5. [Backup e Manutenção](#backup-e-manutenção)

---

## PostgreSQL Local

### Instalação (Ubuntu/Debian)
```bash
sudo apt-get update
sudo apt-get install -y postgresql postgresql-client
sudo service postgresql start
```

### Verificar Status
```bash
sudo service postgresql status
# ou
pg_isready
```

### O setup_database.py faz automaticamente:
1. Instala PostgreSQL se não existir
2. Inicia o serviço
3. Cria usuário `bolla_agent` com senha segura gerada
4. Cria banco `bollanetwork_email`
5. Aplica schema com todas as tabelas
6. Salva config em `data/db_config.json` (permissão 600)

---

## PostgreSQL Existente

Se já tem um PostgreSQL rodando (VPS, Docker, etc.):

```bash
python3 scripts/setup_database.py \
    --mode existing \
    --host "IP_OU_HOSTNAME" \
    --port 5432 \
    --dbname "nome_do_banco" \
    --user "usuario" \
    --password "senha"
```

**Requisitos:**
- Usuário deve ter permissão para CREATE TABLE
- Conexão deve aceitar conexões remotas (pg_hba.conf)
- Porta deve estar acessível (firewall)

---

## Supabase (Cloud)

### Passo a Passo:
1. Crie conta em https://supabase.com
2. Crie um novo projeto
3. Copie: **Project URL** e **anon/service_role key**
4. Execute:
```bash
python3 scripts/setup_database.py \
    --mode supabase \
    --url "https://xxxxx.supabase.co" \
    --key "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
```
5. **IMPORTANTE:** Vá no SQL Editor do Supabase e execute o schema gerado em `data/supabase_schema.sql`

### Row Level Security (RLS):
Para produção, habilite RLS nas tabelas:
```sql
ALTER TABLE email_credentials ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE task_executions ENABLE ROW LEVEL SECURITY;
```

---

## Schema e Tabelas

| Tabela | Função |
|--------|--------|
| `email_credentials` | Credenciais Gmail criptografadas + email do chefe |
| `response_modes` | Modelos de resposta (suporte, vendas, etc.) |
| `email_logs` | Log de todos os emails enviados/recebidos |
| `task_executions` | Tarefas do chefe: status, resultado, relatório |
| `user_preferences` | Preferências do usuário (tom, assinatura, etc.) |
| `learning_history` | Histórico de ajustes feitos pelo chefe |

---

## Backup e Manutenção

### Backup PostgreSQL Local
```bash
pg_dump bollanetwork_email > backup_$(date +%Y%m%d).sql
```

### Limpar logs antigos (>90 dias)
```sql
DELETE FROM email_logs WHERE processed_at < NOW() - INTERVAL '90 days';
DELETE FROM task_executions WHERE started_at < NOW() - INTERVAL '90 days';
```
