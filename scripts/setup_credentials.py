#!/usr/bin/env python3
"""
Personal Email BollaNetwork — Credential Manager
Armazena credenciais do Gmail de forma segura usando Fernet encryption.
"""

import argparse
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "data")
DB_CONFIG_FILE = os.path.join(DATA_DIR, "db_config.json")
KEY_FILE = os.path.join(DATA_DIR, ".fernet_key")


def load_db_config() -> dict:
    if not os.path.exists(DB_CONFIG_FILE):
        print("❌ Banco de dados não configurado. Execute setup_database.py primeiro.")
        sys.exit(1)
    with open(DB_CONFIG_FILE) as f:
        return json.load(f)


def get_or_create_fernet_key() -> bytes:
    """Gera ou carrega a chave Fernet para criptografia."""
    from cryptography.fernet import Fernet

    if os.path.exists(KEY_FILE):
        with open(KEY_FILE, "rb") as f:
            key = f.read().strip()
        return key

    key = Fernet.generate_key()
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(KEY_FILE, "wb") as f:
        f.write(key)
    os.chmod(KEY_FILE, 0o600)
    print("  🔑 Nova chave de criptografia gerada")
    return key


def encrypt_value(value: str, key: bytes) -> str:
    from cryptography.fernet import Fernet
    f = Fernet(key)
    return f.encrypt(value.encode()).decode()


def decrypt_value(encrypted: str, key: bytes) -> str:
    from cryptography.fernet import Fernet
    f = Fernet(key)
    return f.decrypt(encrypted.encode()).decode()


def get_db_connection(config: dict):
    """Retorna conexão baseada no modo configurado."""
    mode = config.get("mode")

    if mode in ("local", "existing"):
        import psycopg2
        return psycopg2.connect(
            host=config["host"],
            port=config["port"],
            dbname=config["dbname"],
            user=config["user"],
            password=config["password"],
        )
    elif mode == "supabase":
        from supabase import create_client
        return create_client(config["url"], config["key"])
    else:
        print(f"❌ Modo de banco desconhecido: {mode}")
        sys.exit(1)


def store_credentials_postgres(config, email, app_password_encrypted, key_ref, boss_email):
    """Armazena credenciais no PostgreSQL."""
    import psycopg2

    conn = get_db_connection(config)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            # Upsert — insere ou atualiza
            cur.execute("""
                INSERT INTO email_credentials (email_address, app_password_encrypted, encryption_key_ref, boss_email)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (email_address) DO UPDATE SET
                    app_password_encrypted = EXCLUDED.app_password_encrypted,
                    encryption_key_ref = EXCLUDED.encryption_key_ref,
                    boss_email = EXCLUDED.boss_email,
                    updated_at = CURRENT_TIMESTAMP
            """, (email, app_password_encrypted, key_ref, boss_email))
        print("  ✅ Credenciais salvas no PostgreSQL")
    finally:
        conn.close()


def store_credentials_supabase(config, email, app_password_encrypted, key_ref, boss_email):
    """Armazena credenciais no Supabase."""
    client = get_db_connection(config)

    data = {
        "email_address": email,
        "app_password_encrypted": app_password_encrypted,
        "encryption_key_ref": key_ref,
        "boss_email": boss_email,
    }

    # Tenta update primeiro, se não existe faz insert
    try:
        existing = client.table("email_credentials").select("id").eq("email_address", email).execute()
        if existing.data:
            client.table("email_credentials").update(data).eq("email_address", email).execute()
        else:
            client.table("email_credentials").insert(data).execute()
        print("  ✅ Credenciais salvas no Supabase")
    except Exception as e:
        print(f"  ❌ Erro ao salvar no Supabase: {e}")
        sys.exit(1)


def validate_email(email: str) -> bool:
    import re
    pattern = r'^[a-zA-Z0-9._%+-]+@gmail\.com$'
    return bool(re.match(pattern, email, re.IGNORECASE))


def validate_app_password(password: str) -> bool:
    clean = password.replace(" ", "")
    return len(clean) == 16 and clean.isalpha()


def main():
    parser = argparse.ArgumentParser(description="Configura credenciais do Gmail")
    parser.add_argument("--email", required=True, help="Endereço Gmail completo")
    parser.add_argument("--app-password", required=True, help="App Password de 16 caracteres")
    parser.add_argument("--boss-email", required=True, help="Email do chefe (autorizado a enviar comandos)")

    args = parser.parse_args()

    print("=" * 55)
    print("📧 Personal Email BollaNetwork — Credential Setup")
    print("=" * 55)

    # Validar email
    if not validate_email(args.email):
        print(f"\n❌ Email inválido: {args.email}")
        print("   O email deve ser um Gmail (exemplo@gmail.com)")
        print("   💡 Contas Google Workspace (@suaempresa.com) também")
        print("      podem funcionar, mas App Passwords devem estar habilitadas pelo admin.")
        sys.exit(1)
    print(f"\n  ✅ Email válido: {args.email}")

    # Validar App Password
    clean_password = args.app_password.replace(" ", "")
    if not validate_app_password(args.app_password):
        print(f"\n❌ App Password inválida!")
        print(f"   Recebido: {'*' * len(clean_password)} ({len(clean_password)} caracteres)")
        print("   Esperado: 16 letras (sem espaços, sem números)")
        print("   💡 Gere em: https://myaccount.google.com/apppasswords")
        sys.exit(1)
    print(f"  ✅ App Password válida ({len(clean_password)} caracteres)")

    # Validar boss email
    if not args.boss_email or "@" not in args.boss_email:
        print(f"\n❌ Email do chefe inválido: {args.boss_email}")
        sys.exit(1)
    print(f"  ✅ Email do chefe: {args.boss_email}")
    print(f"     ⚠️  APENAS emails deste remetente poderão executar tarefas no servidor!")

    # Carregar config do banco
    db_config = load_db_config()
    mode = db_config.get("mode")
    print(f"\n  📦 Banco de dados: {mode}")

    # Criptografar senha
    print("  🔐 Criptografando credenciais...")
    fernet_key = get_or_create_fernet_key()
    encrypted_password = encrypt_value(clean_password, fernet_key)
    key_ref = "local_fernet_key"

    # Salvar no banco
    print("  💾 Salvando no banco de dados...")
    if mode in ("local", "existing"):
        store_credentials_postgres(db_config, args.email, encrypted_password, key_ref, args.boss_email)
    elif mode == "supabase":
        store_credentials_supabase(db_config, args.email, encrypted_password, key_ref, args.boss_email)

    # Salvar email em variável de ambiente (referência)
    env_file = os.path.join(DATA_DIR, ".env")
    with open(env_file, "w") as f:
        f.write(f"GMAIL_ADDRESS={args.email}\n")
        f.write(f"BOSS_EMAIL={args.boss_email}\n")
        f.write(f"DB_MODE={mode}\n")
    os.chmod(env_file, 0o600)

    print(f"\n{'=' * 55}")
    print("✅ CREDENCIAIS CONFIGURADAS COM SUCESSO!")
    print(f"   Email: {args.email}")
    print(f"   Chefe: {args.boss_email}")
    print(f"   Banco: {mode}")
    print(f"   Senha: criptografada com Fernet (AES-128-CBC)")
    print(f"\n   Próximo passo: testar conexão com")
    print(f"   python3 {SCRIPT_DIR}/email_manager.py --action test")
    print(f"{'=' * 55}")


if __name__ == "__main__":
    main()
