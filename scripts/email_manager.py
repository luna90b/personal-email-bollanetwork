#!/usr/bin/env python3
"""
Personal Email BollaNetwork V1.1 — Email Manager
Motor principal: lê, envia, responde emails, gerencia templates, whitelist, logs.
"""

import argparse
import email as email_lib
import email.header
import imaplib
import json
import os
import smtplib
import sys
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from db_helper import (
    load_db_config, get_credentials, get_db_connection, is_supabase,
    log_email, log_task, whitelist_check, whitelist_add, whitelist_list,
    whitelist_remove, IMAP_SERVER, IMAP_PORT, SMTP_SERVER, SMTP_PORT,
)


# ==================== EMAIL HELPERS ====================

def decode_header(raw):
    if not raw:
        return ""
    parts = email_lib.header.decode_header(raw)
    result = []
    for part, charset in parts:
        if isinstance(part, bytes):
            result.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            result.append(part)
    return " ".join(result)


def extract_address(from_field: str) -> str:
    if "<" in from_field and ">" in from_field:
        return from_field.split("<")[1].split(">")[0].strip().lower()
    return from_field.strip().lower()


def extract_name(from_field: str) -> str:
    if "<" in from_field:
        name = from_field.split("<")[0].strip().strip('"').strip("'")
        if name:
            return name
    addr = extract_address(from_field)
    return addr.split("@")[0].replace(".", " ").title()


def get_body(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            if ct == "text/plain":
                payload = part.get_payload(decode=True)
                return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        # Fallback HTML
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                payload = part.get_payload(decode=True)
                return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            return payload.decode(msg.get_content_charset() or "utf-8", errors="replace")
    return ""


# ==================== IMAP ====================

def connect_imap(email_addr, password):
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(email_addr, password)
        return mail
    except imaplib.IMAP4.error as e:
        print(f"❌ Erro IMAP: {e}")
        print("   Verifique: App Password correta? Verificação em 2 etapas ativa? IMAP habilitado?")
        sys.exit(1)


def check_inbox(email_addr, password, limit=10):
    mail = connect_imap(email_addr, password)
    mail.select("INBOX")
    status, msgs = mail.search(None, "UNSEEN")
    if status != "OK" or not msgs[0]:
        mail.logout()
        return []

    ids = msgs[0].split()[-limit:]
    results = []

    for eid in reversed(ids):
        st, data = mail.fetch(eid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
        if st != "OK":
            continue
        msg = email_lib.message_from_bytes(data[0][1])
        results.append({
            "id": eid.decode(),
            "from": decode_header(msg.get("From", "")),
            "subject": decode_header(msg.get("Subject", "(sem assunto)")),
            "date": msg.get("Date", ""),
        })
    mail.logout()
    return results


def read_email(email_addr, password, email_id):
    mail = connect_imap(email_addr, password)
    mail.select("INBOX")
    st, data = mail.fetch(str(email_id).encode(), "(RFC822)")
    if st != "OK":
        mail.logout()
        return None

    msg = email_lib.message_from_bytes(data[0][1])
    result = {
        "id": email_id,
        "from": decode_header(msg.get("From", "")),
        "to": decode_header(msg.get("To", "")),
        "subject": decode_header(msg.get("Subject", "(sem assunto)")),
        "date": msg.get("Date", ""),
        "body": get_body(msg),
        "message_id": msg.get("Message-ID", ""),
    }
    mail.logout()
    return result


# ==================== SMTP ====================

def send_email(email_addr, password, to_addr, subject, body, reply_to_id=None):
    msg = MIMEMultipart()
    msg["From"] = email_addr
    msg["To"] = to_addr
    msg["Subject"] = subject
    if reply_to_id:
        msg["In-Reply-To"] = reply_to_id
        msg["References"] = reply_to_id
    msg.attach(MIMEText(body, "plain", "utf-8"))

    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(email_addr, password)
        server.sendmail(email_addr, to_addr, msg.as_string())
        server.quit()
        return True
    except Exception as e:
        print(f"❌ Erro SMTP: {e}")
        return False


# ==================== RESPONSE MODES ====================

def get_mode(config, mode_name):
    if not is_supabase(config):
        conn = get_db_connection(config)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT name, display_name, tone, format_template, greeting, farewell, examples "
                "FROM response_modes WHERE name = %s", (mode_name,)
            )
            row = cur.fetchone()
        conn.close()
        if row:
            return {"name": row[0], "display_name": row[1], "tone": row[2],
                    "format": row[3], "greeting": row[4], "farewell": row[5], "examples": row[6]}
    else:
        client = get_db_connection(config)
        res = client.table("response_modes").select("*").eq("name", mode_name).execute()
        if res.data:
            r = res.data[0]
            return {"name": r["name"], "display_name": r["display_name"], "tone": r["tone"],
                    "format": r["format_template"], "greeting": r["greeting"],
                    "farewell": r["farewell"], "examples": r.get("examples")}
    return None


def get_default_mode_name(config):
    if not is_supabase(config):
        conn = get_db_connection(config)
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM response_modes WHERE is_default = TRUE LIMIT 1")
            row = cur.fetchone()
        conn.close()
        return row[0] if row else "formal"
    else:
        client = get_db_connection(config)
        res = client.table("response_modes").select("name").eq("is_default", True).limit(1).execute()
        return res.data[0]["name"] if res.data else "formal"


def set_default_mode(config, mode_name):
    if not is_supabase(config):
        conn = get_db_connection(config)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("UPDATE response_modes SET is_default = FALSE")
            cur.execute("UPDATE response_modes SET is_default = TRUE WHERE name = %s", (mode_name,))
        conn.close()
    else:
        client = get_db_connection(config)
        client.table("response_modes").update({"is_default": False}).neq("name", "").execute()
        client.table("response_modes").update({"is_default": True}).eq("name", mode_name).execute()
    print(f"  ✅ Modo padrão: {mode_name}")


def list_modes(config):
    if not is_supabase(config):
        conn = get_db_connection(config)
        with conn.cursor() as cur:
            cur.execute("SELECT name, display_name, is_default, is_custom FROM response_modes ORDER BY id")
            rows = cur.fetchall()
        conn.close()
        return [{"name": r[0], "display_name": r[1], "is_default": r[2], "is_custom": r[3]} for r in rows]
    else:
        client = get_db_connection(config)
        res = client.table("response_modes").select("name, display_name, is_default, is_custom").order("id").execute()
        return res.data or []


def create_mode(config, name, description):
    """Cria template seguindo o padrão interno para garantir qualidade."""
    clean_name = name.lower().replace(" ", "_").replace("-", "_")
    template = {
        "name": clean_name,
        "display_name": name.title(),
        "tone": description,
        "format_template": f"Saudação → Conteúdo no estilo: {description} → Despedida",
        "greeting": "Olá {nome},",
        "farewell": "Atenciosamente,",
        "examples": f"[Template '{name}' — a AI deve gerar resposta seguindo o tom: {description}]",
        "is_custom": True,
        "is_default": False,
    }

    if not is_supabase(config):
        conn = get_db_connection(config)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO response_modes (name, display_name, tone, format_template, "
                "greeting, farewell, examples, is_custom) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (name) DO UPDATE SET "
                "tone=EXCLUDED.tone, format_template=EXCLUDED.format_template, "
                "display_name=EXCLUDED.display_name",
                (template["name"], template["display_name"], template["tone"],
                 template["format_template"], template["greeting"], template["farewell"],
                 template["examples"], True)
            )
        conn.close()
    else:
        client = get_db_connection(config)
        client.table("response_modes").upsert(template).execute()

    print(f"  ✅ Template '{clean_name}' criado!")
    print(f"     Tom: {description}")
    return template


def format_response(mode_data, sender_name, context):
    greeting = mode_data["greeting"].replace("{nome}", sender_name)
    farewell = mode_data["farewell"]
    return f"{greeting}\n\n{context}\n\n{farewell}"


# ==================== NOTIFY BOSS ====================

def notify_boss(email_addr, password, boss_email, subject, body, config):
    """Envia notificação ao Boss."""
    if send_email(email_addr, password, boss_email, subject, body):
        log_email(config, None, "outbound", email_addr, boss_email, subject, body[:500], "notification", False)
        return True
    return False


# ==================== PROCESS LOOP ====================

def process_emails(email_addr, password, boss_email, config):
    """Loop principal: lê inbox, separa Boss vs terceiros, age."""
    print(f"\n🔄 Processando inbox de {email_addr}...")
    print(f"   Boss: {boss_email}")

    emails = check_inbox(email_addr, password, limit=20)
    if not emails:
        print("📭 Nenhum email novo.")
        return {"boss": 0, "replied": 0, "new_contacts": 0}

    default_mode = get_default_mode_name(config)
    stats = {"boss": 0, "replied": 0, "new_contacts": 0}

    for e in emails:
        sender = extract_address(e["from"])
        sender_name = extract_name(e["from"])

        # --- EMAIL DO BOSS ---
        if sender == boss_email.lower():
            stats["boss"] += 1
            print(f"\n  👔 BOSS: {e['subject']}")
            full = read_email(email_addr, password, e["id"])
            if full:
                log_email(config, e["id"], "inbound", sender, email_addr,
                          e["subject"], full["body"][:500], None, True)
                print(f"     📋 Tarefa detectada → Use task_executor.py --email-id {e['id']}")
            continue

        # --- EMAIL DE TERCEIRO ---
        # Checar whitelist
        wl_status = whitelist_check(config, sender)

        if wl_status == "blocked":
            print(f"\n  🚫 BLOQUEADO: {sender} — ignorando")
            continue

        is_new = (wl_status == "new")
        if is_new:
            stats["new_contacts"] += 1
            whitelist_add(config, sender, "whitelisted", sender_name)
            print(f"\n  🆕 NOVO CONTATO: {sender_name} <{sender}>")
        else:
            print(f"\n  📩 {sender_name}: {e['subject']}")

        # Ler email completo
        full = read_email(email_addr, password, e["id"])
        if not full:
            continue

        log_email(config, e["id"], "inbound", sender, email_addr,
                  e["subject"], full["body"][:500], default_mode, False)

        # Gerar resposta automática
        mode_data = get_mode(config, default_mode)
        if mode_data:
            # Aqui o Agent (OpenClaw) deve usar AI para gerar resposta contextual
            # baseado no template + conteúdo do email recebido.
            # O output abaixo é o formato para o Agent processar:
            print(f"     Modo: {default_mode}")
            print(f"     ➡️  Responder com: --action reply --id {e['id']} --mode {default_mode}")
            print(f"        --body \"[RESPOSTA BASEADA NO TEMPLATE E CONTEÚDO]\"")

        # Se contato novo, avisar Boss
        if is_new:
            notification = (
                f"Boss, recebi um email novo de alguém que nunca tinha escrito antes.\n\n"
                f"De: {sender_name} <{sender}>\n"
                f"Assunto: {e['subject']}\n"
                f"Preview: {full['body'][:200]}...\n\n"
                f"Respondi automaticamente com template '{default_mode}'.\n"
                f"Adicionei {sender} na whitelist.\n\n"
                f"Se quiser bloquear esse email, me avise!\n"
                f"— Agent OpenClaw"
            )
            notify_boss(email_addr, password, boss_email,
                        f"[Agent] Novo contato: {sender_name}", notification, config)
            print(f"     📨 Boss notificado sobre novo contato")

        stats["replied"] += 1

    print(f"\n✅ Processamento concluído!")
    print(f"   👔 Boss: {stats['boss']} tarefa(s)")
    print(f"   📩 Respondidos: {stats['replied']}")
    print(f"   🆕 Novos contatos: {stats['new_contacts']}")
    return stats


# ==================== TEST ====================

def test_connection(email_addr, password):
    print("\n🔄 Testando IMAP...")
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(email_addr, password)
        mail.select("INBOX")
        st, msgs = mail.search(None, "ALL")
        total = len(msgs[0].split()) if msgs[0] else 0
        mail.logout()
        print(f"  ✅ IMAP OK — {total} emails no inbox")
    except Exception as e:
        print(f"  ❌ IMAP falhou: {e}")
        return False

    print("\n🔄 Testando SMTP...")
    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(email_addr, password)
        server.quit()
        print("  ✅ SMTP OK — pronto para enviar")
    except Exception as e:
        print(f"  ❌ SMTP falhou: {e}")
        return False

    print("\n✅ Tudo funcionando!")
    return True


# ==================== LOGS & HISTORY ====================

def show_logs(config, limit=20):
    if not is_supabase(config):
        conn = get_db_connection(config)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT processed_at, direction, from_address, to_address, subject, response_mode, is_boss_command "
                "FROM email_logs ORDER BY processed_at DESC LIMIT %s", (limit,)
            )
            rows = cur.fetchall()
        conn.close()
    else:
        client = get_db_connection(config)
        res = client.table("email_logs").select("*").order("processed_at", desc=True).limit(limit).execute()
        rows = [(r["processed_at"], r["direction"], r["from_address"], r["to_address"],
                 r["subject"], r["response_mode"], r["is_boss_command"]) for r in (res.data or [])]

    if not rows:
        print("  📭 Nenhum log encontrado.")
        return

    print(f"\n📋 Últimos {len(rows)} logs:\n")
    for r in rows:
        dt = str(r[0])[:16]
        direction = "📨" if r[1] == "inbound" else "📤"
        boss = " 👔" if r[6] else ""
        mode = f" [{r[5]}]" if r[5] else ""
        print(f"  {dt} {direction} {r[2]} → {r[3]}{boss}{mode}")
        print(f"           {r[4]}")


def show_task_history(config, limit=10):
    if not is_supabase(config):
        conn = get_db_connection(config)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT started_at, status, task_description, attempt_count, result_summary "
                "FROM task_executions ORDER BY started_at DESC LIMIT %s", (limit,)
            )
            rows = cur.fetchall()
        conn.close()
    else:
        client = get_db_connection(config)
        res = client.table("task_executions").select("*").order("started_at", desc=True).limit(limit).execute()
        rows = [(r["started_at"], r["status"], r["task_description"],
                 r["attempt_count"], r["result_summary"]) for r in (res.data or [])]

    if not rows:
        print("  📭 Nenhuma tarefa encontrada.")
        return

    print(f"\n📋 Últimas {len(rows)} tarefas:\n")
    for r in rows:
        dt = str(r[0])[:16]
        status_icon = {"completed": "✅", "failed": "❌", "running": "🔄", "pending": "⏳"}.get(r[1], "❓")
        print(f"  {dt} {status_icon} {r[1].upper()} (tentativas: {r[3]})")
        print(f"           {(r[2] or '')[:80]}")
        if r[4]:
            print(f"           Resultado: {r[4][:80]}")


# ==================== MAIN ====================

def main():
    parser = argparse.ArgumentParser(description="Email Manager V1.1")
    parser.add_argument("--action", required=True,
                        choices=["test", "check", "read", "reply", "send", "process",
                                 "set-mode", "list-modes", "create-mode",
                                 "whitelist-list", "whitelist-remove", "whitelist-block",
                                 "logs", "task-history", "reply-history"])
    parser.add_argument("--id", help="Email ID")
    parser.add_argument("--to", help="Destinatário")
    parser.add_argument("--subject", help="Assunto")
    parser.add_argument("--body", help="Corpo do email")
    parser.add_argument("--mode", help="Template de resposta")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--name", help="Nome do template")
    parser.add_argument("--description", help="Descrição do template")
    parser.add_argument("--email", help="Email (para whitelist)")
    args = parser.parse_args()

    config = load_db_config()

    print("=" * 55)
    print("📧 Personal Email BollaNetwork V1.1")
    print("=" * 55)

    # --- Ações sem credenciais ---
    if args.action == "list-modes":
        modes = list_modes(config)
        print(f"\n📋 Templates de Resposta ({len(modes)}):\n")
        for m in modes:
            default = " ⭐ PADRÃO" if m.get("is_default") else ""
            custom = " 🔧" if m.get("is_custom") else ""
            print(f"  • {m['name']} — {m['display_name']}{default}{custom}")
        return

    if args.action == "create-mode":
        if not args.name or not args.description:
            print("❌ Precisa de: --name e --description")
            sys.exit(1)
        create_mode(config, args.name, args.description)
        return

    if args.action == "set-mode":
        if not args.mode:
            print("❌ Precisa de: --mode NOME")
            sys.exit(1)
        if not get_mode(config, args.mode):
            print(f"❌ Template '{args.mode}' não existe. Use --action list-modes")
            sys.exit(1)
        set_default_mode(config, args.mode)
        return

    if args.action == "whitelist-list":
        entries = whitelist_list(config)
        if not entries:
            print("\n📭 Whitelist vazia.")
            return
        print(f"\n📋 Whitelist ({len(entries)} emails):\n")
        for e in entries:
            name = e.get("name") or e.get("display_name") or ""
            status_icon = "✅" if e.get("status") == "whitelisted" else "🚫"
            email_addr = e.get("email") or e.get("email_address")
            print(f"  {status_icon} {email_addr} {f'({name})' if name else ''}")
        return

    if args.action == "whitelist-remove":
        if not args.email:
            print("❌ Precisa de: --email ENDERECO")
            sys.exit(1)
        whitelist_remove(config, args.email)
        print(f"  ✅ {args.email} removido da whitelist")
        return

    if args.action == "whitelist-block":
        if not args.email:
            print("❌ Precisa de: --email ENDERECO")
            sys.exit(1)
        whitelist_add(config, args.email, "blocked")
        print(f"  🚫 {args.email} bloqueado — nunca mais recebe resposta automática")
        return

    if args.action == "logs":
        show_logs(config, args.limit)
        return

    if args.action in ("task-history", "reply-history"):
        show_task_history(config, args.limit)
        return

    # --- Ações com credenciais ---
    email_addr, password, boss_email = get_credentials(config)

    if args.action == "test":
        test_connection(email_addr, password)

    elif args.action == "check":
        emails = check_inbox(email_addr, password, args.limit)
        if not emails:
            print("\n📭 Nenhum email novo.")
            return
        print(f"\n📬 {len(emails)} email(s) não lido(s):\n")
        for e in emails:
            sender = extract_address(e["from"])
            boss = " 👔 BOSS" if sender == boss_email.lower() else ""
            print(f"  [{e['id']}] {e['from']}")
            print(f"         {e['subject']}{boss}")
            print(f"         {e['date']}\n")

    elif args.action == "read":
        if not args.id:
            print("❌ Precisa de: --id EMAIL_ID")
            sys.exit(1)
        result = read_email(email_addr, password, args.id)
        if result:
            print(f"\n📧 Email #{result['id']}")
            print(f"   De: {result['from']}")
            print(f"   Para: {result['to']}")
            print(f"   Assunto: {result['subject']}")
            print(f"   Data: {result['date']}")
            print(f"\n{'─' * 55}")
            print(result["body"])
            print(f"{'─' * 55}")

    elif args.action == "reply":
        if not args.id or not args.body:
            print("❌ Precisa de: --id e --body")
            sys.exit(1)
        original = read_email(email_addr, password, args.id)
        if not original:
            sys.exit(1)
        reply_to = extract_address(original["from"])
        subj = original["subject"] if original["subject"].startswith("Re:") else f"Re: {original['subject']}"

        mode_name = args.mode or get_default_mode_name(config)
        mode_data = get_mode(config, mode_name)
        body = format_response(mode_data, extract_name(original["from"]), args.body) if mode_data else args.body

        if send_email(email_addr, password, reply_to, subj, body, original.get("message_id")):
            print(f"  ✅ Resposta enviada para {reply_to} [{mode_name}]")
            log_email(config, args.id, "outbound", email_addr, reply_to, subj, body[:500], mode_name, False)

    elif args.action == "send":
        if not args.to or not args.subject or not args.body:
            print("❌ Precisa de: --to, --subject, --body")
            sys.exit(1)
        mode_name = args.mode or get_default_mode_name(config)
        mode_data = get_mode(config, mode_name)
        recipient_name = args.to.split("@")[0].replace(".", " ").title()
        body = format_response(mode_data, recipient_name, args.body) if mode_data else args.body

        if send_email(email_addr, password, args.to, args.subject, body):
            print(f"  ✅ Enviado para {args.to} [{mode_name}]")
            log_email(config, None, "outbound", email_addr, args.to, args.subject, body[:500], mode_name, False)

    elif args.action == "process":
        process_emails(email_addr, password, boss_email, config)


if __name__ == "__main__":
    main()
