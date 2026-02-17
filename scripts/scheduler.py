#!/usr/bin/env python3
"""
Personal Email BollaNetwork V1.1 — Scheduler
Checa inbox em segundo plano. Padrão: Seg-Sex 07-20h, Sáb 08-12h, a cada 10 min.
Usa fuso horário do servidor. Horários configuráveis.
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from db_helper import load_schedule, save_schedule, DATA_DIR, PID_FILE, ensure_data_dir


def is_running() -> bool:
    if not os.path.exists(PID_FILE):
        return False
    with open(PID_FILE) as f:
        pid = f.read().strip()
    try:
        os.kill(int(pid), 0)
        return True
    except (ProcessLookupError, ValueError, OSError):
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        return False


def get_server_timezone() -> str:
    try:
        r = subprocess.run(["timedatectl", "show", "-p", "Timezone", "--value"],
                           capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except Exception:
        pass
    tz = os.environ.get("TZ", "")
    if tz:
        return tz
    try:
        with open("/etc/timezone") as f:
            return f.read().strip()
    except Exception:
        pass
    return "UTC (auto)"


def should_check_now(schedule: dict) -> bool:
    now = datetime.now()
    wd = now.weekday()  # 0=Mon, 6=Sun
    h = now.hour
    if wd == 6:
        return False
    if wd == 5:
        return schedule["saturday_start"] <= h < schedule["saturday_end"]
    return schedule["weekday_start"] <= h < schedule["weekday_end"]


def next_check_info(schedule: dict) -> str:
    now = datetime.now()
    wd = now.weekday()
    h = now.hour
    if should_check_now(schedule):
        return f"Dentro do horário. Próximo check em ~{schedule['interval_minutes']} min."
    if wd == 6:
        return f"Domingo (descanso). Próximo: segunda {schedule['weekday_start']:02d}:00"
    if wd == 5:
        if h < schedule["saturday_start"]:
            return f"Próximo: hoje {schedule['saturday_start']:02d}:00"
        return f"Sábado encerrado. Próximo: segunda {schedule['weekday_start']:02d}:00"
    if h < schedule["weekday_start"]:
        return f"Próximo: hoje {schedule['weekday_start']:02d}:00"
    if h >= schedule["weekday_end"]:
        if wd == 4:
            return f"Sexta encerrada. Próximo: sábado {schedule['saturday_start']:02d}:00"
        return f"Próximo: amanhã {schedule['weekday_start']:02d}:00"
    return "Calculando..."


def run_check():
    try:
        result = subprocess.run(
            [sys.executable, os.path.join(SCRIPT_DIR, "email_manager.py"), "--action", "process"],
            capture_output=True, text=True, timeout=120
        )
        ts = datetime.now().strftime("%H:%M:%S")
        if result.returncode == 0:
            print(f"  [{ts}] ✅ Check OK")
            for line in result.stdout.split("\n"):
                if any(k in line for k in ["Boss:", "Respondidos:", "Novos contatos:", "Nenhum email"]):
                    print(f"           {line.strip()}")
        else:
            print(f"  [{ts}] ⚠️  Erro: {result.stderr[:200]}")
    except subprocess.TimeoutExpired:
        print(f"  [{datetime.now().strftime('%H:%M:%S')}] ⚠️  Timeout")
    except Exception as e:
        print(f"  [{datetime.now().strftime('%H:%M:%S')}] ❌ {e}")


def daemon_loop(schedule: dict):
    ensure_data_dir()
    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))

    def cleanup(signum, frame):
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        sys.exit(0)

    signal.signal(signal.SIGTERM, cleanup)
    signal.signal(signal.SIGINT, cleanup)

    interval = schedule["interval_minutes"] * 60
    tz = get_server_timezone()

    print(f"📧 Scheduler ativo (PID: {os.getpid()}) — TZ: {tz}")
    print(f"   Seg-Sex: {schedule['weekday_start']:02d}:00-{schedule['weekday_end']:02d}:00")
    print(f"   Sábado:  {schedule['saturday_start']:02d}:00-{schedule['saturday_end']:02d}:00")
    print(f"   Intervalo: {schedule['interval_minutes']}min\n")

    while True:
        try:
            schedule = load_schedule()
            interval = schedule["interval_minutes"] * 60
        except Exception:
            pass

        if should_check_now(schedule):
            run_check()

        time.sleep(interval)


def start_daemon(schedule: dict):
    if is_running():
        print("⚠️  Scheduler já está rodando!")
        show_status(schedule)
        return

    print("🚀 Iniciando scheduler em segundo plano...")

    try:
        pid = os.fork()
        if pid > 0:
            time.sleep(1)
            if is_running():
                print(f"  ✅ Rodando (PID: {pid})")
                print(f"     {next_check_info(schedule)}")
            return
    except OSError:
        print("  ⚠️  Fork falhou, rodando em foreground (Ctrl+C para parar)...")
        daemon_loop(schedule)
        return

    # Daemon child
    os.setsid()
    sys.stdin = open(os.devnull, 'r')
    log_file = os.path.join(DATA_DIR, "scheduler.log")
    sys.stdout = open(log_file, 'a')
    sys.stderr = open(log_file, 'a')
    daemon_loop(schedule)


def stop_daemon():
    if not os.path.exists(PID_FILE):
        print("📭 Scheduler não está rodando.")
        return
    with open(PID_FILE) as f:
        pid = int(f.read().strip())
    try:
        os.kill(pid, signal.SIGTERM)
        time.sleep(1)
        print(f"  ✅ Parado (PID: {pid})")
    except ProcessLookupError:
        print("  ℹ️  Processo já encerrado.")
    if os.path.exists(PID_FILE):
        os.remove(PID_FILE)


def show_status(schedule: dict):
    running = is_running()
    tz = get_server_timezone()
    days = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
    now = datetime.now()

    print(f"\n📧 Scheduler Status:")
    print(f"   Estado: {'🟢 RODANDO' if running else '🔴 PARADO'}")
    if running and os.path.exists(PID_FILE):
        with open(PID_FILE) as f:
            print(f"   PID: {f.read().strip()}")
    print(f"   Fuso: {tz}")
    print(f"   Agora: {now.strftime('%H:%M')} ({days[now.weekday()]})")
    print(f"\n   📅 Horários:")
    print(f"      Seg-Sex: {schedule['weekday_start']:02d}:00 — {schedule['weekday_end']:02d}:00")
    print(f"      Sábado:  {schedule['saturday_start']:02d}:00 — {schedule['saturday_end']:02d}:00")
    print(f"      Domingo: Descanso")
    print(f"      Intervalo: {schedule['interval_minutes']} min")
    print(f"\n   {next_check_info(schedule)}")


def validate_hours(start, end, label):
    if not (0 <= start <= 23) or not (0 <= end <= 23):
        print(f"❌ Horários entre 0 e 23. Você informou: {start}-{end}")
        return False
    if start >= end:
        print(f"❌ Início ({start}h) deve ser antes do fim ({end}h) para {label}.")
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description="Scheduler V1.1")
    parser.add_argument("--action", required=True,
                        choices=["start", "stop", "status", "set-hours", "set-interval"])
    parser.add_argument("--weekday-start", type=int)
    parser.add_argument("--weekday-end", type=int)
    parser.add_argument("--saturday-start", type=int)
    parser.add_argument("--saturday-end", type=int)
    parser.add_argument("--minutes", type=int)
    args = parser.parse_args()

    print("=" * 55)
    print("📧 Personal Email BollaNetwork V1.1 — Scheduler")
    print("=" * 55)

    schedule = load_schedule()

    if args.action == "status":
        show_status(schedule)

    elif args.action == "start":
        start_daemon(schedule)

    elif args.action == "stop":
        stop_daemon()

    elif args.action == "set-hours":
        changed = False

        # Weekday hours
        ws = args.weekday_start if args.weekday_start is not None else schedule["weekday_start"]
        we = args.weekday_end if args.weekday_end is not None else schedule["weekday_end"]
        if args.weekday_start is not None or args.weekday_end is not None:
            if not validate_hours(ws, we, "seg-sex"):
                sys.exit(1)
            schedule["weekday_start"] = ws
            schedule["weekday_end"] = we
            changed = True

        # Saturday hours
        ss = args.saturday_start if args.saturday_start is not None else schedule["saturday_start"]
        se = args.saturday_end if args.saturday_end is not None else schedule["saturday_end"]
        if args.saturday_start is not None or args.saturday_end is not None:
            if not validate_hours(ss, se, "sábado"):
                sys.exit(1)
            schedule["saturday_start"] = ss
            schedule["saturday_end"] = se
            changed = True

        if changed:
            save_schedule(schedule)
            print(f"\n  ✅ Horários atualizados:")
            print(f"     Seg-Sex: {schedule['weekday_start']:02d}:00 — {schedule['weekday_end']:02d}:00")
            print(f"     Sábado:  {schedule['saturday_start']:02d}:00 — {schedule['saturday_end']:02d}:00")
            if is_running():
                print("  ℹ️  O scheduler já rodando vai pegar os novos horários automaticamente.")
        else:
            print("  ℹ️  Nenhum horário informado. Use --weekday-start, --weekday-end, etc.")
            show_status(schedule)

    elif args.action == "set-interval":
        if not args.minutes or args.minutes < 1:
            print("❌ Intervalo deve ser pelo menos 1 minuto. Use: --minutes N")
            sys.exit(1)
        if args.minutes > 120:
            print("⚠️  Intervalo muito grande (>2h). Tem certeza?")
        schedule["interval_minutes"] = args.minutes
        save_schedule(schedule)
        print(f"  ✅ Intervalo alterado para {args.minutes} minutos")
        if is_running():
            print("  ℹ️  O scheduler já rodando vai pegar o novo intervalo automaticamente.")


if __name__ == "__main__":
    main()
