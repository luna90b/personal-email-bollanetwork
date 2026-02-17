# Guia do Banco de Dados — V1.1

## Tabelas

| Tabela | O que guarda |
|--------|-------------|
| `email_credentials` | Email + senha criptografada + email do Boss |
| `response_modes` | Templates de resposta (suporte, business, casual, formal + custom) |
| `email_whitelist` | Emails que o Agent já conhece (whitelisted ou blocked) |
| `email_logs` | Log de tudo que foi enviado/recebido |
| `task_executions` | Tarefas do Boss: status, tentativas, resultado, healing log |
| `user_preferences` | Preferências do Boss (tom, assinatura, etc.) |
| `learning_history` | Ajustes de comportamento pedidos pelo Boss |

## Opções de Banco

**PostgreSQL Local** — `setup_database.py --mode local`
- Instala e configura tudo automaticamente
- Cria banco `bollanetwork_email`, user `bolla_agent`
- Ideal para VPS própria

**PostgreSQL Existente** — `setup_database.py --mode existing --host ... --user ... --password ...`
- Conecta e aplica schema

**Supabase** — `setup_database.py --mode supabase --url ... --key ...`
- Precisa executar o SQL manualmente no SQL Editor do Supabase
- Schema salvo em `data/supabase_schema.sql`

## Segurança
- Senhas criptografadas com Fernet (AES-128-CBC)
- Chave em `data/.fernet_key` (permissão 600)
- Config do banco em `data/db_config.json` (permissão 600)
- NUNCA commitar a pasta `data/` no git
