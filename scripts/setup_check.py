#!/usr/bin/env python3
"""
Personal Email BollaNetwork — Dependency Checker
Verifica se todas as dependências estão instaladas e funcionando.
"""

import sys
import subprocess
import shutil

REQUIRED_BINS = ["python3", "pip3"]
REQUIRED_PACKAGES = [
    "cryptography",
    "psycopg2",
    "dotenv",
]
OPTIONAL_PACKAGES = [
    "supabase",
]


def check_binary(name: str) -> bool:
    return shutil.which(name) is not None


def check_python_package(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def main():
    print("=" * 55)
    print("📧 Personal Email BollaNetwork — Verificação de Setup")
    print("=" * 55)

    all_ok = True

    # --- Binários ---
    print("\n🔧 Verificando binários do sistema...")
    for b in REQUIRED_BINS:
        found = check_binary(b)
        status = "✅" if found else "❌"
        print(f"  {status} {b}")
        if not found:
            all_ok = False

    # --- Python version ---
    print(f"\n🐍 Python: {sys.version}")
    if sys.version_info < (3, 8):
        print("  ❌ Python 3.8+ é necessário!")
        all_ok = False
    else:
        print("  ✅ Versão compatível")

    # --- Pacotes obrigatórios ---
    print("\n📦 Verificando pacotes Python obrigatórios...")
    missing = []
    for pkg in REQUIRED_PACKAGES:
        found = check_python_package(pkg)
        status = "✅" if found else "❌"
        print(f"  {status} {pkg}")
        if not found:
            missing.append(pkg)
            all_ok = False

    # --- Pacotes opcionais ---
    print("\n📦 Verificando pacotes opcionais...")
    for pkg in OPTIONAL_PACKAGES:
        found = check_python_package(pkg)
        status = "✅" if found else "⚠️  (opcional)"
        print(f"  {status} {pkg}")

    # --- PostgreSQL ---
    print("\n🐘 Verificando PostgreSQL...")
    if check_binary("psql"):
        print("  ✅ psql encontrado")
        try:
            result = subprocess.run(
                ["psql", "--version"],
                capture_output=True, text=True, timeout=5
            )
            print(f"  ℹ️  {result.stdout.strip()}")
        except Exception:
            pass
    else:
        print("  ⚠️  psql não encontrado (necessário apenas se usar PostgreSQL local)")

    # --- Resultado ---
    print("\n" + "=" * 55)
    if all_ok:
        print("✅ TUDO PRONTO! Todas as dependências estão instaladas.")
        print("   Próximo passo: configurar credenciais do Gmail.")
    else:
        print("❌ FALTAM DEPENDÊNCIAS. Instale com:")
        print(f"   pip3 install -r {get_script_dir()}/requirements.txt")
        if not check_binary("psql"):
            print("   Para PostgreSQL local: sudo apt install postgresql postgresql-client")
    print("=" * 55)

    return 0 if all_ok else 1


def get_script_dir():
    import os
    return os.path.dirname(os.path.abspath(__file__))


if __name__ == "__main__":
    sys.exit(main())
