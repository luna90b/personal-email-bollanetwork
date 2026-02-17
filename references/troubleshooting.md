# Troubleshooting & FAQ

## Índice
1. [Erros de Autenticação Gmail](#erros-de-autenticacao)
2. [Erros de Banco de Dados](#erros-de-banco)
3. [Erros de Envio/Recebimento](#erros-de-envio)
4. [Erros de Tarefas](#erros-de-tarefas)
5. [FAQ](#faq)

---

## Erros de Autenticação Gmail

### "Invalid credentials" / "Application-specific password required"
- **Causa:** App Password incorreta ou não gerada
- **Solução:**
  1. Verifique que a verificação em 2 etapas está ATIVADA
  2. Gere nova App Password em https://myaccount.google.com/apppasswords
  3. Copie sem espaços (16 letras seguidas)
  4. Reconfigure: `python3 scripts/setup_credentials.py --email ... --app-password ...`

### "IMAP not enabled"
- **Causa:** IMAP desabilitado no Gmail
- **Solução:**
  1. Gmail → Configurações (engrenagem) → Ver todas as configurações
  2. Aba "Encaminhamento e POP/IMAP"
  3. Seção IMAP → Selecionar "Ativar IMAP"
  4. Salvar alterações

### "Too many simultaneous connections"
- **Causa:** Muitas conexões IMAP abertas
- **Solução:** Aguarde 10 minutos. O Gmail limita a ~15 conexões simultâneas.

### "Web login required" / "Less secure apps"
- **Causa:** Google bloqueou acesso
- **Solução:** Use App Password (não senha normal). O Google desativou "apps menos seguros".

---

## Erros de Banco de Dados

### "Connection refused" (PostgreSQL)
- **Causa:** PostgreSQL não está rodando
- **Solução:** `sudo service postgresql start`

### "Authentication failed" (PostgreSQL)
- **Causa:** Credenciais do banco incorretas
- **Solução:** Reconfigure: `python3 scripts/setup_database.py --mode local`

### "Table does not exist" (Supabase)
- **Causa:** Schema não foi executado no Supabase
- **Solução:** Execute o SQL de `data/supabase_schema.sql` no SQL Editor do Supabase

### "Fernet key not found"
- **Causa:** Arquivo `.fernet_key` foi deletado
- **Solução:** Reconfigure credenciais (nova chave será gerada): `python3 scripts/setup_credentials.py ...`
  - ⚠️ Dados criptografados com a chave antiga serão irrecuperáveis

---

## Erros de Envio/Recebimento

### Email não chega ao destinatário
- Verifique pasta Spam do destinatário
- Confirme que o SMTP testou OK: `python3 scripts/email_manager.py --action test`
- Gmail pode limitar envios (~500/dia para contas pessoais)

### Emails não aparecem como não lidos
- O script pode ter marcado como lido. Use `BODY.PEEK` ao invés de `BODY` no fetch

### Encoding errado (caracteres estranhos)
- O sistema usa UTF-8. Se o email original está em outro encoding, pode haver perdas

---

## Erros de Tarefas

### "BLOQUEADO: Comando potencialmente destrutivo"
- **Causa:** Tarefa contém comandos perigosos (rm -rf, shutdown, etc.)
- **Solução:** Normal — é proteção de segurança. Envie a tarefa reformulada.

### "Timeout: tarefa excedeu X minutos"
- **Causa:** Tarefa demorou demais
- **Solução:** Quebre a tarefa em subtarefas menores

### Tarefa executada mas relatório não enviado
- Verifique conexão SMTP
- Veja logs: `SELECT * FROM task_executions WHERE report_sent = FALSE`

---

## FAQ

**P: Posso usar com email Google Workspace?**
R: Sim, desde que o admin permita App Passwords e IMAP.

**P: Posso ter múltiplos emails configurados?**
R: Atualmente, um email por instalação. Para múltiplos, duplique a skill.

**P: Os emails são lidos por terceiros?**
R: Não. Tudo roda no seu servidor/VPS. Nenhum dado sai para a Anthropic ou OpenClaw.

**P: Como revogar o acesso?**
R: Vá em https://myaccount.google.com/apppasswords e delete a senha do "OpenClaw Agent".

**P: Posso usar com Outlook/Yahoo?**
R: Não, esta skill é específica para Gmail. Os servidores IMAP/SMTP são hardcoded para Gmail.
