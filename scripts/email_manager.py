#!/usr/bin/env python3
"""
Personal Email BollaNetwork — Email Manager
Motor principal: lê, envia, responde emails, gerencia modos de resposta.
Integra com Gmail via IMAP/SMTP usando App Password.
"""

import argparse
import email
import email.header
import imaplib
import json
import os
import smtplib
import sys
import time
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "data")
DB_CONFIG_FILE = os.path.join(DATA_DIR, "db_config.json")
KEY_FILE = os.path.join(DATA_DIR, ".fernet_key")
ENV_FILE = os.path.join(DATA_DIR, ".env")

IMAP_SERVER = "imap.gmail.com"
IMAP_PORT = 993
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587


# ==================== UTILITIES ====================

def load_env() -> dict:
    """Carrega variáveis do arquivo .env."""
    env = {}
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE) as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    return env


def load_db_config() -> dict:
    if not os.path.exists(DB_CONFIG_FILE):
        print("❌ Banco não configurado. Execute setup_database.py primeiro.")
        sys.exit(1)
    with open(DB_CONFIG_FILE) as f:
        return json.load(f)


def get_fernet_key() -> bytes:
    if not os.path.exists(KEY_FILE):
        print("❌ Chave de criptografia não encontrada. Execute setup_credentials.py primeiro.")
        sys.exit(1)
    with open(KEY_FILE, "rb") as f:
        return f.read().strip()


def decrypt_value(encrypted: str, key: bytes) -> str:
    from cryptography.fernet import Fernet
    f = Fernet(key)
    return f.decrypt(encrypted.encode()).decode()


def get_db_connection(config: dict):
    mode = config.get("mode")
    if mode in ("local", "existing"):
        import psycopg2
        return psycopg2.connect(
            host=config["host"], port=config["port"],
            dbname=config["dbname"], user=config["user"],
            password=config["password"],
        )
    elif mode == "supabase":
        from supabase import create_client
        return create_client(config["url"], config["key"])
    else:
        raise ValueError(f"Modo desconhecido: {mode}")


def get_credentials() -> tuple:
    """Retorna (email, password_decrypted, boss_email) do banco."""
    db_config = load_db_config()
    fernet_key = get_fernet_key()
    mode = db_config.get("mode")

    if mode in ("local", "existing"):
        import psycopg2
        conn = get_db_connection(db_config)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT email_address, app_password_encrypted, boss_email "
                    "FROM email_credentials ORDER BY id DESC LIMIT 1"
                )
                row = cur.fetchone()
                if not row:
                    print("❌ Nenhuma credencial encontrada. Execute setup_credentials.py.")
                    sys.exit(1)
                email_addr = row[0]
                password = decrypt_value(row[1], fernet_key)
                boss_email = row[2]
        finally:
            conn.close()
    elif mode == "supabase":
        client = get_db_connection(db_config)
        result = client.table("email_credentials").select("*").order("id", desc=True).limit(1).execute()
        if not result.data:
            print("❌ Nenhuma credencial encontrada.")
            sys.exit(1)
        row = result.data[0]
        email_addr = row["email_address"]
        password = decrypt_value(row["app_password_encrypted"], fernet_key)
        boss_email = row["boss_email"]

    return email_addr, password, boss_email


def log_email(db_config, email_id, direction, from_addr, to_addr, subject, body_preview, mode, is_boss):
    """Registra ação de email no banco para auditoria."""
    m = db_config.get("mode")
    try:
        if m in ("local", "existing"):
            conn = get_db_connection(db_config)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO email_logs (email_id, direction, from_address, to_address, subject, body_preview, response_mode, is_boss_command) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (email_id, direction, from_addr, to_addr, subject, body_preview[:500] if body_preview else None, mode, is_boss)
                )
            conn.close()
        elif m == "supabase":
            client = get_db_connection(db_config)
            client.table("email_logs").insert({
                "email_id": email_id,
                "direction": direction,
                "from_address": from_addr,
                "to_address": to_addr,
                "subject": subject,
                "body_preview": (body_preview or "")[:500],
                "response_mode": mode,
                "is_boss_command": is_boss,
            }).execute()
    except Exception as e:
        print(f"  ⚠️  Erro ao registrar log: {e}")


def decode_header_value(raw):
    """Decodifica cabeçalhos de email com encoding."""
    if raw is None:
        return ""
    decoded_parts = email.header.decode_header(raw)
    result = []
    for part, charset in decoded_parts:
        if isinstance(part, bytes):
            result.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            result.append(part)
    return " ".join(result)


def extract_email_address(from_field: str) -> str:
    """Extrai apenas o endereço de email de um campo From."""
    if "<" in from_field and ">" in from_field:
        return from_field.split("<")[1].split(">")[0].strip().lower()
    return from_field.strip().lower()


def get_email_body(msg) -> str:
    """Extrai corpo do email (texto puro)."""
    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            if ct == "text/plain":
                payload = part.get_payload(decode=True)
                charset = part.get_content_charset() or "utf-8"
                return payload.decode(charset, errors="replace")
            elif ct == "text/html":
                payload = part.get_payload(decode=True)
                charset = part.get_content_charset() or "utf-8"
                return payload.decode(charset, errors="replace")
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            return payload.decode(charset, errors="replace")
    return ""


# ==================== IMAP OPERATIONS ====================

def connect_imap(email_addr: str, password: str) -> imaplib.IMAP4_SSL:
    """Conecta ao Gmail IMAP."""
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(email_addr, password)
        return mail
    except imaplib.IMAP4.error as e:
        print(f"❌ Erro de autenticação IMAP: {e}")
        print("   Verifique se:")
        print("   - O App Password está correto")
        print("   - A verificação em 2 etapas está ativada")
        print("   - O acesso IMAP está habilitado (Gmail > Configurações > Encaminhamento e POP/IMAP)")
        sys.exit(1)


def check_inbox(email_addr, password, limit=10):
    """Lista emails não lidos da inbox."""
    mail = connect_imap(email_addr, password)
    mail.select("INBOX")

    status, messages = mail.search(None, "UNSEEN")
    if status != "OK":
        print("⚠️  Não foi possível buscar emails.")
        mail.logout()
        return []

    email_ids = messages[0].split()
    if not email_ids:
        print("📭 Nenhum email não lido encontrado.")
        mail.logout()
        return []

    # Pegar os mais recentes
    recent_ids = email_ids[-limit:]
    results = []

    for eid in reversed(recent_ids):
        status, data = mail.fetch(eid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
        if status != "OK":
            continue
        raw = data[0][1]
        msg = email.message_from_bytes(raw)

        from_field = decode_header_value(msg.get("From", ""))
        subject = decode_header_value(msg.get("Subject", "(sem assunto)"))
        date = msg.get("Date", "")

        results.append({
            "id": eid.decode(),
            "from": from_field,
            "subject": subject,
            "date": date,
        })

    mail.logout()
    return results


def read_email(email_addr, password, email_id):
    """Lê o conteúdo completo de um email."""
    mail = connect_imap(email_addr, password)
    mail.select("INBOX")

    status, data = mail.fetch(email_id.encode(), "(RFC822)")
    if status != "OK":
        print(f"❌ Email {email_id} não encontrado.")
        mail.logout()
        return None

    raw = data[0][1]
    msg = email.message_from_bytes(raw)

    result = {
        "id": email_id,
        "from": decode_header_value(msg.get("From", "")),
        "to": decode_header_value(msg.get("To", "")),
        "subject": decode_header_value(msg.get("Subject", "(sem assunto)")),
        "date": msg.get("Date", ""),
        "body": get_email_body(msg),
        "message_id": msg.get("Message-ID", ""),
    }

    mail.logout()
    return result


# ==================== SMTP OPERATIONS ====================

def send_email(email_addr, password, to_addr, subject, body, reply_to_id=None):
    """Envia email via SMTP."""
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
    except smtplib.SMTPAuthenticationError as e:
        print(f"❌ Erro de autenticação SMTP: {e}")
        print("   Verifique o App Password.")
        return False
    except Exception as e:
        print(f"❌ Erro ao enviar email: {e}")
        return False


# ==================== RESPONSE MODES ====================

def get_response_mode(db_config, mode_name):
    """Busca um modelo de resposta pelo nome."""
    m = db_config.get("mode")
    if m in ("local", "existing"):
        conn = get_db_connection(db_config)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT name, display_name, tone, format_template, greeting, farewell, examples "
                    "FROM response_modes WHERE name = %s",
                    (mode_name,)
                )
                row = cur.fetchone()
                if row:
                    return {
                        "name": row[0], "display_name": row[1], "tone": row[2],
                        "format": row[3], "greeting": row[4], "farewell": row[5],
                        "examples": row[6],
                    }
        finally:
            conn.close()
    elif m == "supabase":
        client = get_db_connection(db_config)
        result = client.table("response_modes").select("*").eq("name", mode_name).execute()
        if result.data:
            r = result.data[0]
            return {
                "name": r["name"], "display_name": r["display_name"], "tone": r["tone"],
                "format": r["format_template"], "greeting": r["greeting"],
                "farewell": r["farewell"], "examples": r.get("examples"),
            }
    return None


def get_default_mode(db_config):
    """Retorna o modo padrão."""
    m = db_config.get("mode")
    if m in ("local", "existing"):
        conn = get_db_connection(db_config)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT name FROM response_modes WHERE is_default = TRUE LIMIT 1"
                )
                row = cur.fetchone()
                return row[0] if row else "profissional"
        finally:
            conn.close()
    elif m == "supabase":
        client = get_db_connection(db_config)
        result = client.table("response_modes").select("name").eq("is_default", True).limit(1).execute()
        if result.data:
            return result.data[0]["name"]
    return "profissional"


def set_default_mode(db_config, mode_name):
    """Define um modo como padrão."""
    m = db_config.get("mode")
    if m in ("local", "existing"):
        conn = get_db_connection(db_config)
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE response_modes SET is_default = FALSE")
                cur.execute("UPDATE response_modes SET is_default = TRUE WHERE name = %s", (mode_name,))
        finally:
            conn.close()
    elif m == "supabase":
        client = get_db_connection(db_config)
        client.table("response_modes").update({"is_default": False}).neq("name", "").execute()
        client.table("response_modes").update({"is_default": True}).eq("name", mode_name).execute()

    print(f"  ✅ Modo padrão alterado para: {mode_name}")


def list_modes(db_config):
    """Lista todos os modos de resposta."""
    m = db_config.get("mode")
    modes = []
    if m in ("local", "existing"):
        conn = get_db_connection(db_config)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT name, display_name, is_default, is_custom FROM response_modes ORDER BY id"
                )
                for row in cur.fetchall():
                    modes.append({
                        "name": row[0], "display_name": row[1],
                        "is_default": row[2], "is_custom": row[3],
                    })
        finally:
            conn.close()
    elif m == "supabase":
        client = get_db_connection(db_config)
        result = client.table("response_modes").select("name, display_name, is_default, is_custom").order("id").execute()
        modes = result.data or []
    return modes


def create_custom_mode(db_config, name, description):
    """Cria um novo modo de resposta usando AI para gerar o template."""
    # Gera template baseado na descrição
    template = {
        "name": name.lower().replace(" ", "_"),
        "display_name": name.title(),
        "tone": description,
        "format_template": f"Saudação → Conteúdo no tom '{description}' → Despedida",
        "greeting": "Olá {nome},",
        "farewell": "Atenciosamente,",
        "examples": f"Exemplo de resposta no estilo '{name}': [A ser gerado pela AI com base no contexto do email]",
        "is_custom": True,
        "is_default": False,
    }

    m = db_config.get("mode")
    if m in ("local", "existing"):
        conn = get_db_connection(db_config)
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO response_modes (name, display_name, tone, format_template, greeting, farewell, examples, is_custom) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (name) DO UPDATE SET "
                    "tone = EXCLUDED.tone, format_template = EXCLUDED.format_template",
                    (template["name"], template["display_name"], template["tone"],
                     template["format_template"], template["greeting"], template["farewell"],
                     template["examples"], True)
                )
        finally:
            conn.close()
    elif m == "supabase":
        client = get_db_connection(db_config)
        client.table("response_modes").upsert(template).execute()

    print(f"  ✅ Modo '{name}' criado com sucesso!")
    print(f"     Tom: {description}")
    print(f"     Use com: --mode {template['name']}")
    return template


def format_response(mode_data: dict, sender_name: str, context: str) -> str:
    """Formata resposta usando o modelo escolhido."""
    greeting = mode_data["greeting"].replace("{nome}", sender_name)
    farewell = mode_data["farewell"]

    response = f"""{greeting}

{context}

{farewell}"""
    return response


# ==================== PREFERENCES ====================

def update_preference(db_config, key, value):
    """Atualiza uma preferência do usuário."""
    m = db_config.get("mode")
    if m in ("local", "existing"):
        conn = get_db_connection(db_config)
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO user_preferences (key, value) VALUES (%s, %s) "
                    "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = CURRENT_TIMESTAMP",
                    (key, value)
                )
        finally:
            conn.close()
    elif m == "supabase":
        client = get_db_connection(db_config)
        client.table("user_preferences").upsert({"key": key, "value": value}).execute()
    print(f"  ✅ Preferência atualizada: {key} = {value}")


# ==================== PROCESS LOOP ====================

def process_emails(email_addr, password, boss_email, db_config):
    """Loop principal: processa emails não lidos, separa boss commands de emails normais."""
    print(f"\n🔄 Processando emails para {email_addr}...")
    print(f"   Chefe autorizado: {boss_email}")

    emails = check_inbox(email_addr, password, limit=20)
    if not emails:
        return

    default_mode = get_default_mode(db_config)
    print(f"   Modo padrão de resposta: {default_mode}")

    boss_emails = []
    regular_emails = []

    for e in emails:
        sender = extract_email_address(e["from"])
        if sender == boss_email.lower():
            boss_emails.append(e)
        else:
            regular_emails.append(e)

    print(f"\n   📬 Total não lidos: {len(emails)}")
    print(f"   👔 Do chefe: {len(boss_emails)}")
    print(f"   👤 De terceiros: {len(regular_emails)}")

    # Processar emails do chefe → TAREFAS
    for e in boss_emails:
        print(f"\n   🔔 TAREFA DO CHEFE: {e['subject']}")
        full = read_email(email_addr, password, e["id"])
        if full:
            log_email(db_config, e["id"], "inbound", extract_email_address(e["from"]),
                       email_addr, e["subject"], full.get("body", ""), None, True)

            # Output para o agent executar a tarefa
            print(f"   📋 Tarefa detectada:")
            print(f"      De: {e['from']}")
            print(f"      Assunto: {e['subject']}")
            print(f"      Conteúdo: {full['body'][:300]}...")
            print(f"   ➡️  Use task_executor.py --email-id {e['id']} para executar")

    # Processar emails regulares → RESPOSTAS
    for e in regular_emails:
        print(f"\n   📩 Email regular: {e['subject']} (de {e['from']})")
        full = read_email(email_addr, password, e["id"])
        if full:
            log_email(db_config, e["id"], "inbound", extract_email_address(e["from"]),
                       email_addr, e["subject"], full.get("body", ""), default_mode, False)

            # Extrair nome do remetente
            sender_name = e["from"].split("<")[0].strip().strip('"') or "você"

            print(f"      Modo: {default_mode}")
            print(f"      ➡️  Responder com: --action reply --id {e['id']} --mode {default_mode}")

    print(f"\n✅ Processamento concluído!")


# ==================== TEST CONNECTION ====================

def test_connection(email_addr, password):
    """Testa conexão IMAP e SMTP."""
    print("\n🔄 Testando conexão IMAP...")
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(email_addr, password)
        mail.select("INBOX")
        status, messages = mail.search(None, "ALL")
        total = len(messages[0].split()) if messages[0] else 0
        mail.logout()
        print(f"  ✅ IMAP OK — {total} emails na inbox")
    except Exception as e:
        print(f"  ❌ IMAP falhou: {e}")
        return False

    print("\n🔄 Testando conexão SMTP...")
    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(email_addr, password)
        server.quit()
        print("  ✅ SMTP OK — pronto para enviar emails")
    except Exception as e:
        print(f"  ❌ SMTP falhou: {e}")
        return False

    print("\n✅ Todas as conexões funcionando!")
    return True


# ==================== MAIN ====================

def main():
    parser = argparse.ArgumentParser(description="Personal Email BollaNetwork — Email Manager")
    parser.add_argument("--action", required=True,
                        choices=["test", "check", "read", "reply", "send", "process",
                                 "set-mode", "list-modes", "create-mode", "update-preferences"],
                        help="Ação a executar")
    parser.add_argument("--id", help="ID do email (para read/reply)")
    parser.add_argument("--to", help="Destinatário (para send)")
    parser.add_argument("--subject", help="Assunto (para send)")
    parser.add_argument("--body", help="Corpo do email")
    parser.add_argument("--mode", help="Modo de resposta")
    parser.add_argument("--limit", type=int, default=10, help="Limite de emails (para check)")
    parser.add_argument("--name", help="Nome do novo modo (para create-mode)")
    parser.add_argument("--description", help="Descrição do modo (para create-mode)")
    parser.add_argument("--key", help="Chave da preferência (para update-preferences)")
    parser.add_argument("--value", help="Valor da preferência (para update-preferences)")

    args = parser.parse_args()
    db_config = load_db_config()

    print("=" * 55)
    print("📧 Personal Email BollaNetwork — Email Manager")
    print("=" * 55)

    # Ações que não precisam de credenciais
    if args.action == "list-modes":
        modes = list_modes(db_config)
        print(f"\n📋 Modelos de Resposta Disponíveis ({len(modes)}):\n")
        for m in modes:
            default = " ⭐ PADRÃO" if m.get("is_default") else ""
            custom = " 🔧 Custom" if m.get("is_custom") else ""
            print(f"  • {m['name']} — {m['display_name']}{default}{custom}")
        return

    if args.action == "create-mode":
        if not args.name or not args.description:
            print("❌ Necessário: --name e --description")
            sys.exit(1)
        create_custom_mode(db_config, args.name, args.description)
        return

    if args.action == "set-mode":
        if not args.mode:
            print("❌ Necessário: --mode NOME_DO_MODO")
            sys.exit(1)
        mode_data = get_response_mode(db_config, args.mode)
        if not mode_data:
            print(f"❌ Modo '{args.mode}' não encontrado. Use --action list-modes para ver opções.")
            sys.exit(1)
        set_default_mode(db_config, args.mode)
        return

    if args.action == "update-preferences":
        if not args.key or not args.value:
            print("❌ Necessário: --key e --value")
            sys.exit(1)
        update_preference(db_config, args.key, args.value)
        return

    # Ações que precisam de credenciais
    email_addr, password, boss_email = get_credentials()

    if args.action == "test":
        test_connection(email_addr, password)

    elif args.action == "check":
        emails = check_inbox(email_addr, password, args.limit)
        if emails:
            print(f"\n📬 {len(emails)} email(s) não lido(s):\n")
            for e in emails:
                sender = extract_email_address(e["from"])
                boss_flag = " 👔 CHEFE" if sender == boss_email.lower() else ""
                print(f"  [{e['id']}] {e['from']}")
                print(f"         {e['subject']}{boss_flag}")
                print(f"         {e['date']}")
                print()

    elif args.action == "read":
        if not args.id:
            print("❌ Necessário: --id EMAIL_ID")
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
        if not args.id:
            print("❌ Necessário: --id EMAIL_ID")
            sys.exit(1)
        if not args.body:
            print("❌ Necessário: --body 'Conteúdo da resposta'")
            sys.exit(1)

        original = read_email(email_addr, password, args.id)
        if not original:
            sys.exit(1)

        reply_to = extract_email_address(original["from"])
        subject = f"Re: {original['subject']}" if not original["subject"].startswith("Re:") else original["subject"]

        # Aplicar modo de resposta
        mode_name = args.mode or get_default_mode(db_config)
        mode_data = get_response_mode(db_config, mode_name)

        if mode_data:
            sender_name = original["from"].split("<")[0].strip().strip('"') or "você"
            body = format_response(mode_data, sender_name, args.body)
        else:
            body = args.body

        if send_email(email_addr, password, reply_to, subject, body, original.get("message_id")):
            print(f"  ✅ Resposta enviada para {reply_to}")
            print(f"     Modo: {mode_name}")
            log_email(db_config, args.id, "outbound", email_addr, reply_to, subject, body[:500], mode_name, False)
        else:
            print("  ❌ Falha ao enviar resposta")

    elif args.action == "send":
        if not args.to or not args.subject or not args.body:
            print("❌ Necessário: --to, --subject, --body")
            sys.exit(1)

        mode_name = args.mode or get_default_mode(db_config)
        mode_data = get_response_mode(db_config, mode_name)

        if mode_data:
            recipient_name = args.to.split("@")[0].replace(".", " ").title()
            body = format_response(mode_data, recipient_name, args.body)
        else:
            body = args.body

        if send_email(email_addr, password, args.to, args.subject, body):
            print(f"  ✅ Email enviado para {args.to}")
            print(f"     Assunto: {args.subject}")
            print(f"     Modo: {mode_name}")
            log_email(db_config, None, "outbound", email_addr, args.to, args.subject, body[:500], mode_name, False)

    elif args.action == "process":
        process_emails(email_addr, password, boss_email, db_config)


if __name__ == "__main__":
    main()
