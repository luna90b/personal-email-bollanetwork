# Resolução de Problemas — V1.1

## Gmail

**"Invalid credentials"**
→ App Password errada. Gere nova em https://myaccount.google.com/apppasswords

**"IMAP not enabled"**
→ Gmail → Configurações → Encaminhamento e POP/IMAP → Ativar IMAP

**"Too many connections"**
→ Espere 10 min. Gmail limita ~15 conexões simultâneas.

## Banco de Dados

**"Connection refused"**
→ PostgreSQL parado. Execute: `sudo service postgresql start`

**"Table does not exist" (Supabase)**
→ Execute o SQL de `data/supabase_schema.sql` no SQL Editor do Supabase

**"Fernet key not found"**
→ Reconfigure credenciais (gera nova chave). Dados antigos serão perdidos.

## Scheduler

**"Scheduler já rodando"**
→ Normal. Use `--action stop` antes de `--action start` se quiser reiniciar.

**Scheduler não checa no horário**
→ Verifique fuso horário: `--action status`
→ O scheduler usa o relógio do servidor

**"Fork falhou"**
→ Sistema não suporta background process. Rode em foreground (Ctrl+C para parar).

## Tarefas

**"BLOQUEADO: Comando destrutivo"**
→ Normal — segurança. Reformule sem comandos perigosos (rm -rf, shutdown, etc.)

**Falhou 3x**
→ Leia o relatório de erro. O Agent explica o que tentou e sugere solução.
→ Healing logs salvos em `data/healing_EMAILID.log`

## Whitelist

**Agent respondeu email indesejado**
→ Bloqueie: `email_manager.py --action whitelist-block --email spam@lixo.com`

**Agent não responde email que deveria**
→ Verifique se não está bloqueado: `--action whitelist-list`
