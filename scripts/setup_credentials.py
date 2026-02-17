#!/usr/bin/env python3
"""
Personal Email BollaNetwork V1.1 — Credential Setup
Armazena credenciais Gmail criptografadas no banco.
"""

import argparse
import os
import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from db_helper import (
    load_db_config, get_or_create_fernet_key, encrypt_value,
    get_db_connection, is_supabase, DATA_DIR, ENV_FILE, ensure_data_dir
)


def validate_email(email: str) -> bool:
    return bool(re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', email))


def validate_app_password(pw: str) -> bool:
    clean = pw.replace(" ", "")
    return len(clean) == 16 and clean.isalpha()


def main():
    parser = argparse.ArgumentParser(description="Credential Setup V1.1")
    parser.add_argument("--email", required=True, help="Email Gmail do Agent")
    parser.add_argument("--app-password", required=True, help="App Password (16 letras)")
    parser.add_argument("--boss-email", required=True, help="Email do Boss (dono)")
    args = parser.parse_args()

    print("=" * 55)
    print("📧 Personal Email BollaNetwork V1.1 — Credentials")
    print("=" * 55)

    # Validações
    if not validate_email(args.email):
        print(f"\n❌ Email inválido: {args.email}")
        sys.exit(1)
    print(f"\n  ✅ Email do Agent: {args.email}")

    clean_pw = args.app_password.replace(" ", "")
    if not validate_app_password(args.app_password):
        print(f"\n❌ App Password inválida! ({len(clean_pw)} caracteres, esperava 16 letras)")
        print("   Gere em: https://myaccount.google.com/apppasswords")
        sys.exit(1)
    print(f"  ✅ App Password: {'*' * 12}{clean_pw[-4:]}")

    if not validate_email(args.boss_email):
        print(f"\n❌ Email do Boss inválido: {args.boss_email}")
        sys.exit(1)
    print(f"  ✅ Email do Boss: {args.boss_email}")
    print(f"     ⚠️  APENAS este email poderá enviar tarefas para executar!")

    # Criptografar e salvar
    config = load_db_config()
    fernet_key = get_or_create_fernet_key()
    encrypted_pw = encrypt_value(clean_pw, fernet_key)

    if not is_supabase(config):
        conn = get_db_connection(config)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO email_credentials (email_address, app_password_encrypted, boss_email) "
                "VALUES (%s, %s, %s) ON CONFLICT (email_address) DO UPDATE SET "
                "app_password_encrypted=EXCLUDED.app_password_encrypted, "
                "boss_email=EXCLUDED.boss_email, updated_at=CURRENT_TIMESTAMP",
                (args.email, encrypted_pw, args.boss_email)
            )
        conn.close()
    else:
        client = get_db_connection(config)
        client.table("email_credentials").upsert({
            "email_address": args.email,
            "app_password_encrypted": encrypted_pw,
            "boss_email": args.boss_email,
        }).execute()

    # Salvar .env de referência
    ensure_data_dir()
    with open(ENV_FILE, "w") as f:
        f.write(f"GMAIL_ADDRESS={args.email}\n")
        f.write(f"BOSS_EMAIL={args.boss_email}\n")
        f.write(f"DB_MODE={config.get('mode')}\n")
    os.chmod(ENV_FILE, 0o600)

    print(f"\n{'=' * 55}")
    print("✅ CREDENCIAIS SALVAS COM SUCESSO!")
    print(f"   Criptografia: Fernet (AES-128-CBC)")
    print(f"\n   Próximo: python3 {SCRIPT_DIR}/email_manager.py --action test")
    print(f"{'=' * 55}")


if __name__ == "__main__":
    main()
