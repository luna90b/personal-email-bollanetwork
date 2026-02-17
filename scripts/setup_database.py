#!/usr/bin/env python3
"""
Personal Email BollaNetwork V1.1 — Database Setup
Configura PostgreSQL local, existente ou Supabase.
"""

import argparse
import os
import subprocess
import sys
import secrets
import string

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from db_helper import DATA_DIR, save_db_config, ensure_data_dir

SQL_SCHEMA = """
-- Personal Email BollaNetwork V1.1 — Schema

CREATE TABLE IF NOT EXISTS email_credentials (
    id SERIAL PRIMARY KEY,
    email_address VARCHAR(255) NOT NULL UNIQUE,
    app_password_encrypted TEXT NOT NULL,
    encryption_key_ref VARCHAR(100) NOT NULL DEFAULT 'local_fernet_key',
    boss_email VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS response_modes (
    id SERIAL PRIMARY KEY,
    name VARCHAR(50) NOT NULL UNIQUE,
    display_name VARCHAR(100) NOT NULL,
    tone TEXT NOT NULL,
    format_template TEXT NOT NULL,
    greeting TEXT NOT NULL,
    farewell TEXT NOT NULL,
    examples TEXT,
    is_default BOOLEAN DEFAULT FALSE,
    is_custom BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS email_whitelist (
    id SERIAL PRIMARY KEY,
    email_address VARCHAR(255) NOT NULL UNIQUE,
    display_name VARCHAR(255) DEFAULT '',
    status VARCHAR(20) DEFAULT 'whitelisted' CHECK (status IN ('whitelisted', 'blocked')),
    first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS email_logs (
    id SERIAL PRIMARY KEY,
    email_id VARCHAR(255),
    direction VARCHAR(10) NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    from_address VARCHAR(255) NOT NULL,
    to_address VARCHAR(255) NOT NULL,
    subject TEXT,
    body_preview TEXT,
    response_mode VARCHAR(50),
    is_boss_command BOOLEAN DEFAULT FALSE,
    processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS task_executions (
    id SERIAL PRIMARY KEY,
    email_id VARCHAR(255) NOT NULL,
    boss_email VARCHAR(255) NOT NULL,
    task_description TEXT NOT NULL,
    status VARCHAR(20) DEFAULT 'pending'
        CHECK (status IN ('pending','running','completed','failed','cancelled')),
    attempt_count INTEGER DEFAULT 0,
    result_summary TEXT,
    error_message TEXT,
    healing_log TEXT,
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP,
    report_sent BOOLEAN DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS user_preferences (
    id SERIAL PRIMARY KEY,
    key VARCHAR(100) NOT NULL UNIQUE,
    value TEXT NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS learning_history (
    id SERIAL PRIMARY KEY,
    instruction TEXT NOT NULL,
    applied_change TEXT NOT NULL,
    instructed_by VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 4 templates padrão V1.1
INSERT INTO response_modes (name, display_name, tone, format_template, greeting, farewell, examples, is_default)
VALUES
    ('suporte', 'Suporte Técnico',
     'Profissional e empático. Reconhece o problema, oferece solução clara, demonstra que se importa.',
     'Saudação calorosa → Reconhecimento do problema → Solução passo a passo → Oferta de ajuda extra → Despedida cordial',
     'Olá {nome}, obrigado por entrar em contato!',
     'Se precisar de mais alguma coisa, estou por aqui. Abraço!',
     'Ex1: "Olá João, obrigado por entrar em contato! Vi que você está com dificuldade no acesso. Isso geralmente acontece quando o cache do navegador está cheio. Tente limpar o cache (Ctrl+Shift+Del) e acessar novamente. Se não resolver, me avisa que busco outra solução! Abraço!" | Ex2: "Oi Maria, entendi o problema com o boleto. Acabei de reenviar para seu email. Deve chegar em alguns minutos. Qualquer coisa, é só responder aqui!"',
     FALSE),
    ('business', 'Empresarial / Negócios',
     'Profissional mas caloroso. Focado em oportunidades, gera confiança, demonstra competência sem ser frio.',
     'Saudação profissional → Contexto/referência → Proposta de valor → Próximos passos → Disponibilidade',
     'Olá {nome}, bom dia!',
     'Fico à disposição para avançarmos. Um abraço,',
     'Ex1: "Olá Carlos, bom dia! Agradeço o interesse em nossos serviços. Com base no que você descreveu, acredito que o plano Pro seria ideal — ele cobre exatamente o volume que vocês precisam com suporte prioritário. Posso preparar uma proposta personalizada? Fico à disposição!" | Ex2: "Olá Ana, recebi sua proposta e achei muito interessante. Gostaria de agendar uma conversa para alinhar os detalhes. Terça ou quarta funcionam para você?"',
     FALSE),
    ('casual', 'Pessoal / Amigável',
     'Informal e amigável. Como um amigo respondendo — natural, sem frescura, direto ao ponto mas simpático.',
     'Saudação descontraída → Resposta direta → Complemento útil → Despedida simples',
     'E aí {nome}! Tudo bem?',
     'Qualquer coisa, é só chamar!',
     'Ex1: "E aí Pedro! Tudo bem? Sobre o churrasco de sábado — pode deixar que eu levo as bebidas. Que horas vocês pensam em começar? Qualquer coisa, é só chamar!" | Ex2: "Oi Carol! Vi seu email. Sobre aquele arquivo, acabei de te mandar pelo Drive. Dá uma olhada e me fala o que achou!"',
     FALSE),
    ('formal', 'Ultra-formal / Institucional',
     'Linguagem corporativa rigorosa. Sem informalidade, sem emojis, sem gírias. Para contextos que exigem máxima formalidade.',
     'Prezado(a) → Acusar recebimento → Conteúdo estruturado → Encerramento formal → Atenciosamente',
     'Prezado(a) Sr(a). {nome},',
     'Atenciosamente,',
     'Ex1: "Prezado Sr. Silva, acusamos o recebimento de sua correspondência datada de 15/02/2026. Em atenção à sua solicitação, informamos que a documentação será encaminhada ao setor competente para análise no prazo de 5 dias úteis. Permanecemos à disposição para eventuais esclarecimentos. Atenciosamente," | Ex2: "Prezada Sra. Costa, em referência ao contrato nº 2024-089, informamos que as condições propostas foram aprovadas pela diretoria. Solicitamos o envio dos documentos complementares para formalização. Atenciosamente,"',
     TRUE)
ON CONFLICT (name) DO NOTHING;
"""


def gen_password(length=24):
    chars = string.ascii_letters + string.digits
    return ''.join(secrets.choice(chars) for _ in range(length))


def setup_local(args):
    print("\n🐘 Configurando PostgreSQL local...")

    # Instalar se não existir
    try:
        subprocess.run(["psql", "--version"], capture_output=True, check=True)
        print("  ✅ PostgreSQL já instalado")
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("  📦 Instalando PostgreSQL...")
        subprocess.run(["sudo", "apt-get", "update", "-y"], capture_output=True)
        res = subprocess.run(
            ["sudo", "apt-get", "install", "-y", "postgresql", "postgresql-client"],
            capture_output=True
        )
        if res.returncode != 0:
            print(f"  ❌ Erro na instalação. Tente manualmente: sudo apt install postgresql")
            sys.exit(1)
        print("  ✅ Instalado")

    # Iniciar
    subprocess.run(["sudo", "service", "postgresql", "start"], capture_output=True)

    db_name = "bollanetwork_email"
    db_user = "bolla_agent"
    db_pass = gen_password()

    sql_cmds = f"""
    DO $$ BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{db_user}') THEN
            CREATE ROLE {db_user} WITH LOGIN PASSWORD '{db_pass}';
        ELSE
            ALTER ROLE {db_user} WITH PASSWORD '{db_pass}';
        END IF;
    END $$;
    SELECT 'CREATE DATABASE {db_name} OWNER {db_user}'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname='{db_name}')\\gexec
    GRANT ALL PRIVILEGES ON DATABASE {db_name} TO {db_user};
    """

    proc = subprocess.run(
        ["sudo", "-u", "postgres", "psql"],
        input=sql_cmds, capture_output=True, text=True
    )
    if proc.returncode != 0:
        print(f"  ⚠️  {proc.stderr.strip()}")

    # Schema
    import psycopg2
    conn = psycopg2.connect(host="localhost", port=5432, dbname=db_name, user=db_user, password=db_pass)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(SQL_SCHEMA)
    conn.close()
    print("  ✅ Banco e tabelas criados")

    config = {"mode": "local", "host": "localhost", "port": 5432,
              "dbname": db_name, "user": db_user, "password": db_pass}
    save_db_config(config)
    print("\n✅ PostgreSQL local pronto!")


def setup_existing(args):
    print(f"\n🐘 Conectando ao PostgreSQL em {args.host}:{args.port}...")
    import psycopg2
    conn = psycopg2.connect(
        host=args.host, port=args.port, dbname=args.dbname,
        user=args.user, password=args.password
    )
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(SQL_SCHEMA)
    conn.close()
    print("  ✅ Schema aplicado")

    config = {"mode": "existing", "host": args.host, "port": args.port,
              "dbname": args.dbname, "user": args.user, "password": args.password}
    save_db_config(config)
    print("\n✅ PostgreSQL existente configurado!")


def setup_supabase(args):
    print(f"\n☁️  Configurando Supabase...")
    ensure_data_dir()
    schema_file = os.path.join(DATA_DIR, "supabase_schema.sql")
    with open(schema_file, "w") as f:
        f.write(SQL_SCHEMA)

    print("  ✅ Conexão configurada")
    print(f"\n  ⚠️  IMPORTANTE: Execute o schema no SQL Editor do Supabase!")
    print(f"  📄 Schema salvo em: {schema_file}")

    config = {"mode": "supabase", "url": args.url, "key": args.key}
    save_db_config(config)
    print("\n✅ Supabase configurado!")


def main():
    parser = argparse.ArgumentParser(description="Database Setup V1.1")
    parser.add_argument("--mode", required=True, choices=["local", "existing", "supabase"])
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--dbname", default="bollanetwork_email")
    parser.add_argument("--user")
    parser.add_argument("--password")
    parser.add_argument("--url")
    parser.add_argument("--key")
    args = parser.parse_args()

    print("=" * 55)
    print("📧 Personal Email BollaNetwork V1.1 — Database Setup")
    print("=" * 55)

    if args.mode == "local":
        setup_local(args)
    elif args.mode == "existing":
        if not all([args.user, args.password]):
            print("❌ Precisa de --user e --password")
            sys.exit(1)
        setup_existing(args)
    elif args.mode == "supabase":
        if not all([args.url, args.key]):
            print("❌ Precisa de --url e --key")
            sys.exit(1)
        setup_supabase(args)


if __name__ == "__main__":
    main()
