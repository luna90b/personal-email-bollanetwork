#!/usr/bin/env python3
"""
Personal Email BollaNetwork V1.1 — Dependency Checker
Verifica se tudo está instalado antes de configurar.
"""

import sys
import subprocess
import shutil

REQUIRED_BINS = ["python3", "pip3"]
REQUIRED_PACKAGES = ["cryptography", "psycopg2", "dotenv", "apscheduler"]
OPTIONAL_PACKAGES = ["supabase"]


def check_binary(name: str) -> bool:
    return shutil.which(name) is not None


def check_package(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def main():
    print("=" * 55)
    print("📧 Personal Email BollaNetwork V1.1 — Setup Check")
    print("=" * 55)

    ok = True

    print("\n🔧 Binários do sistema:")
    for b in REQUIRED_BINS:
        found = check_binary(b)
        print(f"  {'✅' if found else '❌'} {b}")
        if not found:
            ok = False

    print(f"\n🐍 Python: {sys.version.split()[0]}")
    if sys.version_info < (3, 8):
        print("  ❌ Precisa de Python 3.8 ou superior!")
        ok = False
    else:
        print("  ✅ Versão OK")

    print("\n📦 Pacotes obrigatórios:")
    missing = []
    for pkg in REQUIRED_PACKAGES:
        found = check_package(pkg)
        print(f"  {'✅' if found else '❌'} {pkg}")
        if not found:
            missing.append(pkg)
            ok = False

    print("\n📦 Pacotes opcionais:")
    for pkg in OPTIONAL_PACKAGES:
        found = check_package(pkg)
        print(f"  {'✅' if found else '⚠️  (opcional)'} {pkg}")

    print("\n🐘 PostgreSQL:")
    if check_binary("psql"):
        print("  ✅ psql encontrado")
    else:
        print("  ⚠️  psql não encontrado (só precisa se usar PostgreSQL local)")

    print("\n" + "=" * 55)
    if ok:
        print("✅ TUDO PRONTO! Pode prosseguir com a configuração.")
    else:
        import os
        script_dir = os.path.dirname(os.path.abspath(__file__))
        print("❌ FALTAM COISAS. Instale com:")
        print(f"   pip3 install -r {script_dir}/requirements.txt")
    print("=" * 55)

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
