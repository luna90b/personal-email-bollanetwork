#!/usr/bin/env python3
"""
Personal Email BollaNetwork — Task Executor
Executa tarefas recebidas por email do chefe via sub-agents.
Monitora execução e envia relatório por email quando finalizado.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "data")
DB_CONFIG_FILE = os.path.join(DATA_DIR, "db_config.json")
KEY_FILE = os.path.join(DATA_DIR, ".fernet_key")


def load_db_config() -> dict:
    with open(DB_CONFIG_FILE) as f:
        return json.load(f)


def get_fernet_key() -> bytes:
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
    raise ValueError(f"Modo desconhecido: {mode}")


def get_credentials():
    db_config = load_db_config()
    fernet_key = get_fernet_key()
    mode = db_config.get("mode")

    if mode in ("local", "existing"):
        conn = get_db_connection(db_config)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT email_address, app_password_encrypted, boss_email "
                    "FROM email_credentials ORDER BY id DESC LIMIT 1"
                )
                row = cur.fetchone()
                if not row:
                    sys.exit(1)
                return row[0], decrypt_value(row[1], fernet_key), row[2]
        finally:
            conn.close()
    elif mode == "supabase":
        client = get_db_connection(db_config)
        result = client.table("email_credentials").select("*").order("id", desc=True).limit(1).execute()
        if not result.data:
            sys.exit(1)
        r = result.data[0]
        return r["email_address"], decrypt_value(r["app_password_encrypted"], fernet_key), r["boss_email"]


def log_task(db_config, email_id, boss_email, description, status, result_summary=None, error_msg=None):
    """Registra ou atualiza tarefa no banco."""
    mode = db_config.get("mode")
    now = datetime.now().isoformat()

    if mode in ("local", "existing"):
        conn = get_db_connection(db_config)
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                if status == "pending":
                    cur.execute(
                        "INSERT INTO task_executions (email_id, boss_email, task_description, status) "
                        "VALUES (%s, %s, %s, %s) RETURNING id",
                        (email_id, boss_email, description, status)
                    )
                    return cur.fetchone()[0]
                else:
                    cur.execute(
                        "UPDATE task_executions SET status = %s, result_summary = %s, "
                        "error_message = %s, completed_at = %s WHERE email_id = %s "
                        "ORDER BY id DESC LIMIT 1",
                        (status, result_summary, error_msg, now, email_id)
                    )
        finally:
            conn.close()
    elif mode == "supabase":
        client = get_db_connection(db_config)
        if status == "pending":
            result = client.table("task_executions").insert({
                "email_id": email_id,
                "boss_email": boss_email,
                "task_description": description,
                "status": status,
            }).execute()
            return result.data[0]["id"] if result.data else None
        else:
            client.table("task_executions").update({
                "status": status,
                "result_summary": result_summary,
                "error_message": error_msg,
                "completed_at": now,
            }).eq("email_id", email_id).execute()
    return None


def mark_report_sent(db_config, email_id):
    """Marca que o relatório foi enviado."""
    mode = db_config.get("mode")
    if mode in ("local", "existing"):
        conn = get_db_connection(db_config)
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE task_executions SET report_sent = TRUE WHERE email_id = %s",
                    (email_id,)
                )
        finally:
            conn.close()
    elif mode == "supabase":
        client = get_db_connection(db_config)
        client.table("task_executions").update({"report_sent": True}).eq("email_id", email_id).execute()


def read_email_content(email_addr, password, email_id):
    """Lê o conteúdo do email usando email_manager."""
    try:
        result = subprocess.run(
            [sys.executable, os.path.join(SCRIPT_DIR, "email_manager.py"),
             "--action", "read", "--id", email_id],
            capture_output=True, text=True, timeout=30
        )
        return result.stdout
    except Exception as e:
        return f"Erro ao ler email: {e}"


def execute_task_via_subagent(task_description: str, task_id: int) -> dict:
    """
    Executa tarefa via sub-agent do OpenClaw.
    Cria um subprocess que delega a tarefa e faz ping até concluir.
    """
    print(f"\n  🤖 Iniciando sub-agent para tarefa #{task_id}...")
    print(f"     Descrição: {task_description[:200]}")

    started_at = datetime.now()
    result = {
        "success": False,
        "output": "",
        "error": None,
        "duration": "",
    }

    # Criar arquivo temporário com a tarefa para o sub-agent
    task_file = os.path.join(DATA_DIR, f"task_{task_id}.json")
    task_data = {
        "id": task_id,
        "description": task_description,
        "status": "running",
        "started_at": started_at.isoformat(),
    }

    with open(task_file, "w") as f:
        json.dump(task_data, f, indent=2)

    # Tentar executar via OpenClaw sub-agent
    try:
        # Método 1: Via openclaw CLI (se disponível)
        openclaw_bin = "openclaw"
        try:
            proc = subprocess.run(
                [openclaw_bin, "--print", "--dangerously-skip-permissions",
                 "-m", f"Execute esta tarefa e retorne o resultado em JSON: {task_description}"],
                capture_output=True, text=True, timeout=300
            )
            if proc.returncode == 0:
                result["success"] = True
                result["output"] = proc.stdout.strip()
            else:
                result["error"] = proc.stderr.strip() or "Erro desconhecido"
        except FileNotFoundError:
            # Método 2: Fallback — executar como comando bash se for um comando direto
            print("  ⚠️  OpenClaw CLI não encontrado, tentando execução direta...")

            # Verificar se é um comando seguro (não destrutivo)
            dangerous_commands = ["rm -rf", "mkfs", "dd if=", "> /dev/", ":(){ ", "shutdown", "reboot"]
            is_dangerous = any(cmd in task_description.lower() for cmd in dangerous_commands)

            if is_dangerous:
                result["error"] = "BLOQUEADO: Comando potencialmente destrutivo detectado. Requer confirmação do chefe."
                result["output"] = "Tarefa bloqueada por segurança."
            else:
                try:
                    proc = subprocess.run(
                        ["bash", "-c", task_description],
                        capture_output=True, text=True, timeout=120
                    )
                    result["success"] = proc.returncode == 0
                    result["output"] = proc.stdout.strip() or "(sem saída)"
                    if proc.stderr:
                        result["output"] += f"\n\nStderr:\n{proc.stderr.strip()}"
                except subprocess.TimeoutExpired:
                    result["error"] = "Timeout: tarefa excedeu 2 minutos"

    except subprocess.TimeoutExpired:
        result["error"] = "Timeout: tarefa excedeu 5 minutos"
    except Exception as e:
        result["error"] = str(e)

    ended_at = datetime.now()
    duration = ended_at - started_at
    result["duration"] = str(duration).split(".")[0]

    # Atualizar arquivo de tarefa
    task_data["status"] = "completed" if result["success"] else "failed"
    task_data["completed_at"] = ended_at.isoformat()
    task_data["result"] = result
    with open(task_file, "w") as f:
        json.dump(task_data, f, indent=2)

    return result


def build_report(task_description, email_date, result) -> str:
    """Constrói o relatório estilo funcionário → chefe."""
    now = datetime.now().strftime("%d/%m/%Y %H:%M")
    status_emoji = "✅" if result["success"] else "❌"
    status_text = "CONCLUÍDA" if result["success"] else "FALHA"

    report = f"""📋 RELATÓRIO DE TAREFA EXECUTADA
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📌 Tarefa: {task_description}
📅 Recebida: {email_date}
⏱️  Concluída: {now}
⏳ Tempo total: {result['duration']}

{status_emoji} STATUS: {status_text}

📝 O QUE FOI FEITO:
{result['output'][:2000]}
"""

    if result.get("error"):
        report += f"""
⚠️  ERROS/OBSERVAÇÕES:
{result['error']}
"""

    report += f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🤖 Executado por: OpenClaw Agent — Personal Email BollaNetwork
📧 Este relatório foi gerado automaticamente.
"""
    return report


def send_report_email(email_addr, password, boss_email, subject, report, original_message_id=None):
    """Envia relatório por email ao chefe."""
    import smtplib
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText

    msg = MIMEMultipart()
    msg["From"] = email_addr
    msg["To"] = boss_email
    msg["Subject"] = f"Re: {subject} [RELATÓRIO]"

    if original_message_id:
        msg["In-Reply-To"] = original_message_id
        msg["References"] = original_message_id

    msg.attach(MIMEText(report, "plain", "utf-8"))

    try:
        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(email_addr, password)
        server.sendmail(email_addr, boss_email, msg.as_string())
        server.quit()
        print(f"  ✅ Relatório enviado para {boss_email}")
        return True
    except Exception as e:
        print(f"  ❌ Erro ao enviar relatório: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Task Executor — Executa tarefas do chefe")
    parser.add_argument("--email-id", required=True, help="ID do email com a tarefa")
    parser.add_argument("--boss-email", help="Email do chefe (validação extra)")
    parser.add_argument("--dry-run", action="store_true", help="Simula execução sem executar")

    args = parser.parse_args()

    print("=" * 55)
    print("📧 Personal Email BollaNetwork — Task Executor")
    print("=" * 55)

    db_config = load_db_config()
    email_addr, password, boss_email = get_credentials()

    # Validar boss email se fornecido
    if args.boss_email and args.boss_email.lower() != boss_email.lower():
        print(f"❌ SEGURANÇA: Email '{args.boss_email}' NÃO corresponde ao chefe cadastrado!")
        print(f"   Cadastrado: {boss_email}")
        sys.exit(1)

    # Ler email da tarefa
    print(f"\n📧 Lendo email #{args.email_id}...")
    import email as email_lib
    import email.header
    import imaplib

    try:
        mail = imaplib.IMAP4_SSL("imap.gmail.com", 993)
        mail.login(email_addr, password)
        mail.select("INBOX")

        status, data = mail.fetch(args.email_id.encode(), "(RFC822)")
        if status != "OK":
            print(f"❌ Email {args.email_id} não encontrado.")
            sys.exit(1)

        raw = data[0][1]
        msg = email_lib.message_from_bytes(raw)

        # Extrair remetente
        from_raw = msg.get("From", "")
        decoded_parts = email_lib.header.decode_header(from_raw)
        from_decoded = ""
        for part, charset in decoded_parts:
            if isinstance(part, bytes):
                from_decoded += part.decode(charset or "utf-8", errors="replace")
            else:
                from_decoded += part

        sender_email = from_decoded
        if "<" in sender_email:
            sender_email = sender_email.split("<")[1].split(">")[0]
        sender_email = sender_email.strip().lower()

        # VALIDAÇÃO DE SEGURANÇA
        if sender_email != boss_email.lower():
            print(f"\n🚫 SEGURANÇA: Email de {sender_email} NÃO é do chefe cadastrado ({boss_email})!")
            print("   Tarefas só podem ser executadas por emails do chefe autorizado.")
            print("   Este email será tratado como email regular (sem execução de comandos).")
            mail.logout()
            sys.exit(1)

        # Extrair conteúdo
        subject = ""
        subj_decoded = email_lib.header.decode_header(msg.get("Subject", ""))
        for part, charset in subj_decoded:
            if isinstance(part, bytes):
                subject += part.decode(charset or "utf-8", errors="replace")
            else:
                subject += part

        email_date = msg.get("Date", datetime.now().isoformat())
        message_id = msg.get("Message-ID", "")

        # Extrair corpo
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    payload = part.get_payload(decode=True)
                    charset = part.get_content_charset() or "utf-8"
                    body = payload.decode(charset, errors="replace")
                    break
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                charset = msg.get_content_charset() or "utf-8"
                body = payload.decode(charset, errors="replace")

        mail.logout()

    except Exception as e:
        print(f"❌ Erro ao ler email: {e}")
        sys.exit(1)

    task_description = body.strip()
    print(f"\n  📋 Tarefa identificada:")
    print(f"     De: {from_decoded}")
    print(f"     Assunto: {subject}")
    print(f"     Conteúdo: {task_description[:300]}")

    if args.dry_run:
        print("\n  🔍 DRY RUN — Tarefa não será executada.")
        print("     Remove --dry-run para executar de verdade.")
        return

    # Registrar tarefa como pendente
    task_id = log_task(db_config, args.email_id, boss_email, task_description, "pending")
    print(f"\n  📝 Tarefa registrada: #{task_id}")

    # Executar via sub-agent
    log_task(db_config, args.email_id, boss_email, task_description, "running")
    result = execute_task_via_subagent(task_description, task_id or 0)

    # Atualizar status
    final_status = "completed" if result["success"] else "failed"
    log_task(db_config, args.email_id, boss_email, task_description,
             final_status, result["output"][:2000], result.get("error"))

    # Construir e enviar relatório
    print("\n  📋 Construindo relatório...")
    report = build_report(task_description, email_date, result)
    print(report)

    print("\n  📨 Enviando relatório ao chefe...")
    if send_report_email(email_addr, password, boss_email, subject, report, message_id):
        mark_report_sent(db_config, args.email_id)
        print("\n✅ Tarefa processada e relatório enviado com sucesso!")
    else:
        print("\n⚠️  Tarefa processada mas falha ao enviar relatório por email.")


if __name__ == "__main__":
    main()
