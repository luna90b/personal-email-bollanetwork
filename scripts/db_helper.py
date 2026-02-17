#!/usr/bin/env python3
"""
Personal Email BollaNetwork V1.1 — Database Helper
Módulo compartilhado por todos os scripts. Centraliza acesso ao banco,
criptografia, credenciais e logging.
"""

import json
import os
import sys
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
DATA_DIR = os.path.join(SKILL_DIR, "data")
DB_CONFIG_FILE = os.path.join(DATA_DIR, "db_config.json")
KEY_FILE = os.path.join(DATA_DIR, ".fernet_key")
ENV_FILE = os.path.join(DATA_DIR, ".env")
SCHEDULE_FILE = os.path.join(DATA_DIR, "schedule.json")
PID_FILE = os.path.join(DATA_DIR, "scheduler.pid")

# Gmail servers
IMAP_SERVER = "imap.gmail.com"
IMAP_PORT = 993
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587


def ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


# ==================== CONFIG ====================

def load_db_config() -> dict:
    if not os.path.exists(DB_CONFIG_FILE):
        print("❌ Banco não configurado. Execute setup_database.py primeiro.")
        sys.exit(1)
    with open(DB_CONFIG_FILE) as f:
        return json.load(f)


def save_db_config(config: dict):
    ensure_data_dir()
    with open(DB_CONFIG_FILE, "w") as f:
        json.dump(config, f, indent=2)
    os.chmod(DB_CONFIG_FILE, 0o600)


def load_env() -> dict:
    env = {}
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE) as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    return env


def load_schedule() -> dict:
    defaults = {
        "weekday_start": 7, "weekday_end": 20,
        "saturday_start": 8, "saturday_end": 12,
        "interval_minutes": 10,
        "timezone": "server",
    }
    if os.path.exists(SCHEDULE_FILE):
        with open(SCHEDULE_FILE) as f:
            saved = json.load(f)
        defaults.update(saved)
    return defaults


def save_schedule(schedule: dict):
    ensure_data_dir()
    with open(SCHEDULE_FILE, "w") as f:
        json.dump(schedule, f, indent=2)


# ==================== ENCRYPTION ====================

def get_or_create_fernet_key() -> bytes:
    from cryptography.fernet import Fernet
    if os.path.exists(KEY_FILE):
        with open(KEY_FILE, "rb") as f:
            return f.read().strip()
    key = Fernet.generate_key()
    ensure_data_dir()
    with open(KEY_FILE, "wb") as f:
        f.write(key)
    os.chmod(KEY_FILE, 0o600)
    return key


def get_fernet_key() -> bytes:
    if not os.path.exists(KEY_FILE):
        print("❌ Chave de criptografia não encontrada. Execute setup_credentials.py.")
        sys.exit(1)
    with open(KEY_FILE, "rb") as f:
        return f.read().strip()


def encrypt_value(value: str, key: bytes) -> str:
    from cryptography.fernet import Fernet
    return Fernet(key).encrypt(value.encode()).decode()


def decrypt_value(encrypted: str, key: bytes) -> str:
    from cryptography.fernet import Fernet
    return Fernet(key).decrypt(encrypted.encode()).decode()


# ==================== DATABASE CONNECTION ====================

def get_db_connection(config: dict = None):
    if config is None:
        config = load_db_config()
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
        raise ValueError(f"Modo de banco desconhecido: {mode}")


def is_supabase(config: dict = None) -> bool:
    if config is None:
        config = load_db_config()
    return config.get("mode") == "supabase"


# ==================== CREDENTIALS ====================

def get_credentials(config: dict = None) -> tuple:
    """Retorna (email, password_decrypted, boss_email)."""
    if config is None:
        config = load_db_config()
    fernet_key = get_fernet_key()

    if not is_supabase(config):
        conn = get_db_connection(config)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT email_address, app_password_encrypted, boss_email "
                    "FROM email_credentials ORDER BY id DESC LIMIT 1"
                )
                row = cur.fetchone()
                if not row:
                    print("❌ Nenhuma credencial encontrada.")
                    sys.exit(1)
                return row[0], decrypt_value(row[1], fernet_key), row[2]
        finally:
            conn.close()
    else:
        client = get_db_connection(config)
        result = client.table("email_credentials").select("*").order("id", desc=True).limit(1).execute()
        if not result.data:
            print("❌ Nenhuma credencial encontrada.")
            sys.exit(1)
        r = result.data[0]
        return r["email_address"], decrypt_value(r["app_password_encrypted"], fernet_key), r["boss_email"]


# ==================== LOGGING ====================

def log_email(config, email_id, direction, from_addr, to_addr, subject,
              body_preview, mode, is_boss):
    """Registra ação de email no banco."""
    try:
        if not is_supabase(config):
            conn = get_db_connection(config)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO email_logs (email_id, direction, from_address, to_address, "
                    "subject, body_preview, response_mode, is_boss_command) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (email_id, direction, from_addr, to_addr, subject,
                     (body_preview or "")[:500], mode, is_boss)
                )
            conn.close()
        else:
            client = get_db_connection(config)
            client.table("email_logs").insert({
                "email_id": str(email_id), "direction": direction,
                "from_address": from_addr, "to_address": to_addr,
                "subject": subject, "body_preview": (body_preview or "")[:500],
                "response_mode": mode, "is_boss_command": is_boss,
            }).execute()
    except Exception as e:
        print(f"  ⚠️  Erro ao registrar log: {e}")


def log_task(config, email_id, boss_email, description, status,
             result_summary=None, error_msg=None, attempt=0):
    """Registra ou atualiza tarefa no banco."""
    now = datetime.now().isoformat()
    try:
        if not is_supabase(config):
            conn = get_db_connection(config)
            conn.autocommit = True
            with conn.cursor() as cur:
                if status == "pending":
                    cur.execute(
                        "INSERT INTO task_executions (email_id, boss_email, task_description, "
                        "status, attempt_count) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                        (str(email_id), boss_email, description, status, attempt)
                    )
                    tid = cur.fetchone()[0]
                    conn.close()
                    return tid
                else:
                    cur.execute(
                        "UPDATE task_executions SET status=%s, result_summary=%s, "
                        "error_message=%s, completed_at=%s, attempt_count=%s "
                        "WHERE email_id=%s AND id=(SELECT MAX(id) FROM task_executions WHERE email_id=%s)",
                        (status, result_summary, error_msg, now, attempt,
                         str(email_id), str(email_id))
                    )
            conn.close()
        else:
            client = get_db_connection(config)
            if status == "pending":
                result = client.table("task_executions").insert({
                    "email_id": str(email_id), "boss_email": boss_email,
                    "task_description": description, "status": status,
                    "attempt_count": attempt,
                }).execute()
                return result.data[0]["id"] if result.data else None
            else:
                client.table("task_executions").update({
                    "status": status, "result_summary": result_summary,
                    "error_message": error_msg, "completed_at": now,
                    "attempt_count": attempt,
                }).eq("email_id", str(email_id)).execute()
    except Exception as e:
        print(f"  ⚠️  Erro ao registrar tarefa: {e}")
    return None


# ==================== WHITELIST ====================

def whitelist_check(config, email_addr) -> str:
    """Retorna: 'whitelisted', 'blocked', ou 'new'."""
    email_addr = email_addr.lower().strip()
    try:
        if not is_supabase(config):
            conn = get_db_connection(config)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status FROM email_whitelist WHERE email_address = %s",
                    (email_addr,)
                )
                row = cur.fetchone()
            conn.close()
            return row[0] if row else "new"
        else:
            client = get_db_connection(config)
            result = client.table("email_whitelist").select("status").eq("email_address", email_addr).execute()
            return result.data[0]["status"] if result.data else "new"
    except Exception:
        return "new"


def whitelist_add(config, email_addr, status="whitelisted", name=""):
    """Adiciona email à whitelist."""
    email_addr = email_addr.lower().strip()
    try:
        if not is_supabase(config):
            conn = get_db_connection(config)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO email_whitelist (email_address, display_name, status) "
                    "VALUES (%s, %s, %s) ON CONFLICT (email_address) DO UPDATE SET "
                    "status = EXCLUDED.status, display_name = EXCLUDED.display_name",
                    (email_addr, name, status)
                )
            conn.close()
        else:
            client = get_db_connection(config)
            client.table("email_whitelist").upsert({
                "email_address": email_addr, "display_name": name,
                "status": status,
            }).execute()
    except Exception as e:
        print(f"  ⚠️  Erro whitelist: {e}")


def whitelist_list(config) -> list:
    try:
        if not is_supabase(config):
            conn = get_db_connection(config)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT email_address, display_name, status, first_seen "
                    "FROM email_whitelist ORDER BY first_seen DESC"
                )
                rows = cur.fetchall()
            conn.close()
            return [{"email": r[0], "name": r[1], "status": r[2], "since": str(r[3])} for r in rows]
        else:
            client = get_db_connection(config)
            result = client.table("email_whitelist").select("*").order("first_seen", desc=True).execute()
            return result.data or []
    except Exception:
        return []


def whitelist_remove(config, email_addr):
    email_addr = email_addr.lower().strip()
    try:
        if not is_supabase(config):
            conn = get_db_connection(config)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("DELETE FROM email_whitelist WHERE email_address = %s", (email_addr,))
            conn.close()
        else:
            client = get_db_connection(config)
            client.table("email_whitelist").delete().eq("email_address", email_addr).execute()
    except Exception as e:
        print(f"  ⚠️  Erro: {e}")
