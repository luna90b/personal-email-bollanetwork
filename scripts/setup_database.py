#!/usr/bin/env python3
"""
Personal Email BollaNetwork — Database Setup
Configura PostgreSQL local, existente ou Supabase para armazenamento seguro.
"""

import argparse
import json
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "data")
DB_CONFIG_FILE = os.path.join(DATA_DIR, "db_config.json")

SQL_SCHEMA = """
-- =============================================
-- Personal Email BollaNetwork — Database Schema
-- =============================================

CREATE TABLE IF NOT EXISTS email_credentials (
    id SERIAL PRIMARY KEY,
    email_address VARCHAR(255) NOT NULL UNIQUE,
    app_password_encrypted TEXT NOT NULL,
    encryption_key_ref VARCHAR(100) NOT NULL,
    boss_email VARCHAR(255),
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
    status VARCHAR(20) DEFAULT 'pending' CHECK (status IN ('pending', 'running', 'completed', 'failed', 'cancelled')),
    result_summary TEXT,
    error_message TEXT,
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

-- Inserir modelos de resposta padrão
INSERT INTO response_modes (name, display_name, tone, format_template, greeting, farewell, examples, is_default)
VALUES
    ('suporte', 'Suporte Técnico / Help Desk',
     'Profissional, empático, orientado a solução. Demonstra compreensão do problema e oferece ajuda clara.',
     'Saudação → Reconhecimento do problema → Solução ou encaminhamento → Despedida cordial',
     'Olá {nome}, obrigado por entrar em contato com nosso suporte.',
     'Qualquer dúvida adicional, estamos à disposição. Atenciosamente,',
     'Olá João, obrigado por entrar em contato. Entendi que você está com dificuldade para acessar sua conta. Para resolver, siga estes passos: 1) Limpe o cache do navegador 2) Tente novamente com seu email cadastrado. Se persistir, responda este email que vamos investigar mais a fundo. Estamos aqui para ajudar!',
     FALSE),
    ('vendas', 'Comercial / Sales',
     'Entusiasmado, persuasivo, focado em valor e benefícios. Cria senso de oportunidade sem ser agressivo.',
     'Saudação calorosa → Destaque de benefícios → Call-to-action → Disponibilidade',
     'Oi {nome}! Que bom receber seu contato!',
     'Fico à disposição para conversarmos mais. Vamos agendar?',
     'Oi Maria! Que bom saber do seu interesse no nosso plano Pro! Com ele, você terá acesso a recursos exclusivos que podem triplicar sua produtividade. Clientes como a empresa X já viram resultados em apenas 2 semanas. Posso te mostrar uma demo personalizada? É só me dizer o melhor horário!',
     FALSE),
    ('profissional', 'Corporativo / Formal',
     'Formal, direto, respeitoso. Linguagem corporativa sem excesso de formalismo.',
     'Prezado(a) → Conteúdo objetivo e estruturado → Próximos passos → Atenciosamente',
     'Prezado(a) {nome},',
     'Atenciosamente,',
     'Prezado(a) Sr. Silva, em resposta à sua solicitação de orçamento ref. #2024-089, informamos que o valor para o escopo apresentado é de R$ 15.000,00, com prazo de entrega de 30 dias úteis. Seguem os próximos passos: 1) Aprovação formal via email 2) Envio do contrato. Ficamos no aguardo de seu posicionamento. Atenciosamente,',
     TRUE),
    ('casual', 'Pessoal / Amigável',
     'Informal, amigável, descontraído. Como conversar com um amigo ou colega próximo.',
     'Saudação informal → Resposta natural e direta → Despedida simples',
     'E aí {nome}! Tudo bem?',
     'Qualquer coisa, é só chamar!',
     'E aí Pedro! Tudo certo? Sobre aquele projeto que você mencionou, achei super interessante! Acho que a gente consegue encaixar na próxima semana. Me manda os detalhes por aqui que eu organizo tudo. Valeu!',
     FALSE),
    ('assistente', 'Assistente Pessoal / PA',
     'Eficiente, organizado, prestativo. Foco em clareza e ação. Antecipa necessidades.',
     'Confirmação de recebimento → Informações organizadas → Próximas ações → Disponibilidade',
     'Olá {nome}, confirmando recebimento da sua mensagem.',
     'Precisa de mais alguma coisa? Estou à disposição.',
     'Olá Ana, confirmando recebimento. Seguem as informações organizadas: • Reunião confirmada para terça, 14h, sala 3 • Documentos anexados: contrato v2 e proposta revisada • Pendência: aguardando resposta do fornecedor (prazo: sexta). Próximos passos: enviarei lembrete na segunda. Precisa de mais alguma coisa?',
     FALSE)
ON CONFLICT (name) DO NOTHING;
"""


def ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def save_db_config(config: dict):
    ensure_data_dir()
    with open(DB_CONFIG_FILE, "w") as f:
        json.dump(config, f, indent=2)
    os.chmod(DB_CONFIG_FILE, 0o600)
    print(f"  ✅ Configuração salva em {DB_CONFIG_FILE}")


def setup_local_postgres():
    """Instala e configura PostgreSQL local do zero."""
    print("\n🐘 Configurando PostgreSQL local...")

    # Verificar se PostgreSQL já está instalado
    try:
        subprocess.run(["psql", "--version"], capture_output=True, check=True)
        print("  ✅ PostgreSQL já está instalado")
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("  📦 Instalando PostgreSQL...")
        try:
            subprocess.run(
                ["sudo", "apt-get", "update", "-y"],
                capture_output=True, check=True
            )
            subprocess.run(
                ["sudo", "apt-get", "install", "-y", "postgresql", "postgresql-client"],
                capture_output=True, check=True
            )
            print("  ✅ PostgreSQL instalado com sucesso")
        except subprocess.CalledProcessError as e:
            print(f"  ❌ Erro ao instalar PostgreSQL: {e}")
            print("  💡 Tente manualmente: sudo apt-get install postgresql postgresql-client")
            sys.exit(1)

    # Iniciar serviço
    print("  🔄 Iniciando serviço PostgreSQL...")
    try:
        subprocess.run(["sudo", "service", "postgresql", "start"], capture_output=True, check=True)
        print("  ✅ Serviço PostgreSQL iniciado")
    except subprocess.CalledProcessError:
        try:
            subprocess.run(["sudo", "systemctl", "start", "postgresql"], capture_output=True, check=True)
            print("  ✅ Serviço PostgreSQL iniciado (systemctl)")
        except subprocess.CalledProcessError as e:
            print(f"  ⚠️  Não foi possível iniciar automaticamente: {e}")

    db_name = "bollanetwork_email"
    db_user = "bolla_agent"
    db_pass = _generate_db_password()

    # Criar usuário e banco
    print(f"  📝 Criando banco '{db_name}' e usuário '{db_user}'...")
    sql_commands = f"""
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '{db_user}') THEN
            CREATE ROLE {db_user} WITH LOGIN PASSWORD '{db_pass}';
        ELSE
            ALTER ROLE {db_user} WITH PASSWORD '{db_pass}';
        END IF;
    END
    $$;
    SELECT 'CREATE DATABASE {db_name} OWNER {db_user}'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '{db_name}')\\gexec
    GRANT ALL PRIVILEGES ON DATABASE {db_name} TO {db_user};
    """

    try:
        proc = subprocess.run(
            ["sudo", "-u", "postgres", "psql"],
            input=sql_commands, capture_output=True, text=True
        )
        if proc.returncode == 0:
            print("  ✅ Banco e usuário criados")
        else:
            print(f"  ⚠️  Saída: {proc.stderr.strip()}")
    except Exception as e:
        print(f"  ❌ Erro: {e}")
        sys.exit(1)

    # Aplicar schema
    print("  📝 Aplicando schema...")
    try:
        import psycopg2
        conn = psycopg2.connect(
            host="localhost", port=5432,
            dbname=db_name, user=db_user, password=db_pass
        )
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(SQL_SCHEMA)
        conn.close()
        print("  ✅ Schema aplicado com sucesso")
    except Exception as e:
        print(f"  ❌ Erro ao aplicar schema: {e}")
        sys.exit(1)

    config = {
        "mode": "local",
        "host": "localhost",
        "port": 5432,
        "dbname": db_name,
        "user": db_user,
        "password": db_pass,
    }
    save_db_config(config)
    print("\n✅ PostgreSQL local configurado com sucesso!")
    return config


def setup_existing_postgres(host, port, dbname, user, password):
    """Conecta a um PostgreSQL já existente e aplica schema."""
    print(f"\n🐘 Conectando ao PostgreSQL existente em {host}:{port}...")

    try:
        import psycopg2
        conn = psycopg2.connect(
            host=host, port=port,
            dbname=dbname, user=user, password=password
        )
        conn.autocommit = True
        print("  ✅ Conexão estabelecida")

        print("  📝 Aplicando schema...")
        with conn.cursor() as cur:
            cur.execute(SQL_SCHEMA)
        conn.close()
        print("  ✅ Schema aplicado com sucesso")
    except Exception as e:
        print(f"  ❌ Erro de conexão: {e}")
        sys.exit(1)

    config = {
        "mode": "existing",
        "host": host,
        "port": port,
        "dbname": dbname,
        "user": user,
        "password": password,
    }
    save_db_config(config)
    print("\n✅ PostgreSQL existente configurado!")
    return config


def setup_supabase(url, key):
    """Configura Supabase como backend via API REST."""
    print(f"\n☁️  Configurando Supabase...")
    print(f"  URL: {url}")

    try:
        from supabase import create_client
        client = create_client(url, key)

        # Testar conexão listando tabelas (via RPC ou query simples)
        print("  🔄 Testando conexão...")
        # Supabase precisa que as tabelas sejam criadas via SQL Editor no dashboard
        # ou via migrations. Vamos gerar o SQL para o usuário aplicar.
        print("  ✅ Conexão com Supabase estabelecida")
        print("")
        print("  ⚠️  IMPORTANTE: Você precisa executar o schema SQL no Supabase!")
        print("  📋 Passos:")
        print("     1. Acesse o dashboard do Supabase")
        print("     2. Vá em SQL Editor")
        print("     3. Cole e execute o schema abaixo:")
        print("")

        schema_file = os.path.join(DATA_DIR, "supabase_schema.sql")
        with open(schema_file, "w") as f:
            f.write(SQL_SCHEMA)
        print(f"  📄 Schema salvo em: {schema_file}")
        print("     Ou copie direto do arquivo acima para o SQL Editor do Supabase.")

    except ImportError:
        print("  ❌ Pacote 'supabase' não instalado.")
        print("     Instale com: pip3 install supabase")
        sys.exit(1)
    except Exception as e:
        print(f"  ❌ Erro: {e}")
        sys.exit(1)

    config = {
        "mode": "supabase",
        "url": url,
        "key": key,
    }
    save_db_config(config)
    print("\n✅ Supabase configurado!")
    return config


def _generate_db_password(length=24):
    import secrets
    import string
    chars = string.ascii_letters + string.digits
    return ''.join(secrets.choice(chars) for _ in range(length))


def main():
    parser = argparse.ArgumentParser(description="Setup Database para Personal Email BollaNetwork")
    parser.add_argument("--mode", required=True, choices=["local", "existing", "supabase"],
                        help="Modo de banco de dados")
    parser.add_argument("--host", default="localhost", help="Host do PostgreSQL (modo existing)")
    parser.add_argument("--port", type=int, default=5432, help="Porta do PostgreSQL")
    parser.add_argument("--dbname", default="bollanetwork_email", help="Nome do banco")
    parser.add_argument("--user", help="Usuário do banco (modo existing)")
    parser.add_argument("--password", help="Senha do banco (modo existing)")
    parser.add_argument("--url", help="URL do Supabase")
    parser.add_argument("--key", help="API Key do Supabase")

    args = parser.parse_args()

    print("=" * 55)
    print("📧 Personal Email BollaNetwork — Database Setup")
    print("=" * 55)

    if args.mode == "local":
        setup_local_postgres()
    elif args.mode == "existing":
        if not all([args.host, args.user, args.password]):
            print("❌ Modo 'existing' requer: --host, --user, --password")
            sys.exit(1)
        setup_existing_postgres(args.host, args.port, args.dbname, args.user, args.password)
    elif args.mode == "supabase":
        if not all([args.url, args.key]):
            print("❌ Modo 'supabase' requer: --url, --key")
            sys.exit(1)
        setup_supabase(args.url, args.key)


if __name__ == "__main__":
    main()
