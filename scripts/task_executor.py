#!/usr/bin/env python3
"""
Personal Email BollaNetwork V1.1 — Task Executor + Self-Healing
Executa tarefas do Boss via sub-agents. Se falhar, analisa o erro,
tenta corrigir e re-executar até 3x. Envia relatório ao Boss.
"""

import argparse
import email as email_lib
import email.header
import imaplib
import json
import os
import smtplib
import subprocess
import sys
import time
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from db_helper import (
    load_db_config, get_credentials, get_db_connection, is_supabase,
    log_task, DATA_DIR, IMAP_SERVER, IMAP_PORT, SMTP_SERVER, SMTP_PORT,
)

MAX_ATTEMPTS = 3

# Comandos que NUNCA devem ser executados diretamente
DANGEROUS_PATTERNS = [
    "rm -rf /", "rm -rf /*", "mkfs", "dd if=", "> /dev/sd",
    ":(){ ", "shutdown", "reboot", "halt", "init 0", "init 6",
    "chmod -R 777 /", "chown -R", "format c:",
]


# ==================== SELF-HEALING MODULE ====================

class SelfHealingMonitor:
    """
    Módulo de auto-correção. Spawna junto com cada tarefa.
    Analisa logs, identifica erros, tenta corrigir automaticamente.
    """

    def __init__(self, task_id, task_description):
        self.task_id = task_id
        self.task_description = task_description
        self.attempts = []
        self.healing_log = []

    def log(self, msg):
        timestamp = datetime.now().strftime("%H:%M:%S")
        entry = f"[{timestamp}] {msg}"
        self.healing_log.append(entry)
        print(f"  🔧 Healing: {msg}")

    def analyze_error(self, stderr: str, stdout: str, returncode: int) -> dict:
        """Analisa o erro e retorna diagnóstico + possível correção."""
        stderr_lower = stderr.lower()
        stdout_lower = stdout.lower()
        combined = f"{stderr_lower} {stdout_lower}"

        diagnosis = {
            "error_type": "unknown",
            "description": stderr[:300] if stderr else f"Exit code: {returncode}",
            "fix_command": None,
            "fix_description": None,
            "can_auto_fix": False,
        }

        # --- Padrões de erro conhecidos ---

        # Pacote/módulo não encontrado
        if "modulenotfounderror" in combined or "no module named" in combined:
            module_name = self._extract_module_name(stderr)
            if module_name:
                diagnosis.update({
                    "error_type": "missing_module",
                    "description": f"Módulo Python '{module_name}' não instalado",
                    "fix_command": f"pip3 install {module_name} --break-system-packages",
                    "fix_description": f"Instalando módulo {module_name}",
                    "can_auto_fix": True,
                })

        elif "command not found" in combined or "no such file or directory" in combined:
            cmd = self._extract_missing_command(stderr)
            if cmd:
                diagnosis.update({
                    "error_type": "missing_command",
                    "description": f"Comando '{cmd}' não encontrado no sistema",
                    "fix_command": f"sudo apt-get install -y {cmd} 2>/dev/null || pip3 install {cmd} --break-system-packages 2>/dev/null",
                    "fix_description": f"Tentando instalar {cmd}",
                    "can_auto_fix": True,
                })

        elif "permission denied" in combined:
            diagnosis.update({
                "error_type": "permission_denied",
                "description": "Sem permissão para executar",
                "fix_description": "Tentando com permissões ajustadas",
                "can_auto_fix": False,
            })

        elif "connection refused" in combined or "could not connect" in combined:
            diagnosis.update({
                "error_type": "connection_error",
                "description": "Erro de conexão — serviço pode estar offline",
                "fix_description": "Aguardando 10s e tentando novamente",
                "fix_command": "sleep 10",
                "can_auto_fix": True,
            })

        elif "disk full" in combined or "no space left" in combined:
            diagnosis.update({
                "error_type": "disk_full",
                "description": "Disco cheio",
                "fix_command": "sudo apt-get clean && sudo journalctl --vacuum-time=3d",
                "fix_description": "Limpando cache do sistema",
                "can_auto_fix": True,
            })

        elif "timeout" in combined or "timed out" in combined:
            diagnosis.update({
                "error_type": "timeout",
                "description": "Operação demorou demais",
                "fix_description": "Tentando novamente com timeout maior",
                "can_auto_fix": True,
            })

        elif "syntaxerror" in combined:
            diagnosis.update({
                "error_type": "syntax_error",
                "description": "Erro de sintaxe no código",
                "can_auto_fix": False,
            })

        elif returncode != 0 and stderr:
            diagnosis.update({
                "error_type": "general_error",
                "description": stderr[:300],
                "can_auto_fix": False,
            })

        return diagnosis

    def attempt_fix(self, diagnosis: dict) -> bool:
        """Tenta aplicar a correção automática."""
        if not diagnosis.get("can_auto_fix") or not diagnosis.get("fix_command"):
            self.log(f"Erro não corrigível automaticamente: {diagnosis['error_type']}")
            return False

        self.log(f"Aplicando correção: {diagnosis['fix_description']}")
        try:
            proc = subprocess.run(
                ["bash", "-c", diagnosis["fix_command"]],
                capture_output=True, text=True, timeout=60
            )
            if proc.returncode == 0:
                self.log("Correção aplicada com sucesso!")
                return True
            else:
                self.log(f"Correção falhou: {proc.stderr[:200]}")
                return False
        except subprocess.TimeoutExpired:
            self.log("Correção deu timeout")
            return False
        except Exception as e:
            self.log(f"Erro ao aplicar correção: {e}")
            return False

    def get_full_log(self) -> str:
        return "\n".join(self.healing_log)

    def _extract_module_name(self, error: str) -> str:
        for line in error.split("\n"):
            if "no module named" in line.lower():
                parts = line.split("'")
                if len(parts) >= 2:
                    return parts[1].split(".")[0]
        return ""

    def _extract_missing_command(self, error: str) -> str:
        for line in error.split("\n"):
            if "command not found" in line.lower():
                parts = line.split(":")
                if parts:
                    return parts[0].strip().split("/")[-1]
            if "no such file" in line.lower():
                parts = line.split("'")
                if len(parts) >= 2:
                    return parts[1].split("/")[-1]
        return ""


# ==================== TASK EXECUTION ====================

def is_dangerous(task: str) -> bool:
    task_lower = task.lower()
    return any(pattern in task_lower for pattern in DANGEROUS_PATTERNS)


def execute_with_healing(task_description: str, task_id: int) -> dict:
    """Executa tarefa com módulo de auto-correção rodando junto."""
    healer = SelfHealingMonitor(task_id, task_description)
    healer.log(f"Iniciando tarefa #{task_id}")

    # Checagem de segurança
    if is_dangerous(task_description):
        healer.log("BLOQUEADO: Comando potencialmente destrutivo!")
        return {
            "success": False,
            "output": "",
            "error": "Comando bloqueado por segurança. Reformule a tarefa sem comandos destrutivos.",
            "attempts": 0,
            "healing_log": healer.get_full_log(),
            "duration": "0s",
            "needs_confirmation": True,
        }

    started = datetime.now()
    last_result = None

    for attempt in range(1, MAX_ATTEMPTS + 1):
        healer.log(f"--- Tentativa {attempt}/{MAX_ATTEMPTS} ---")

        result = _run_single_attempt(task_description, healer, attempt)
        last_result = result

        if result["success"]:
            healer.log(f"Tarefa concluída com sucesso na tentativa {attempt}!")
            break

        if attempt < MAX_ATTEMPTS:
            # Analisar erro e tentar corrigir
            diagnosis = healer.analyze_error(
                result.get("stderr", ""),
                result.get("output", ""),
                result.get("returncode", 1)
            )
            healer.log(f"Diagnóstico: {diagnosis['error_type']} — {diagnosis['description']}")

            healer.attempts.append({
                "attempt": attempt,
                "error_type": diagnosis["error_type"],
                "description": diagnosis["description"],
                "fix_applied": diagnosis.get("fix_description"),
            })

            if diagnosis.get("can_auto_fix"):
                fixed = healer.attempt_fix(diagnosis)
                if fixed:
                    healer.log("Correção aplicada. Re-executando...")
                    time.sleep(2)
                    continue
                else:
                    healer.log("Correção falhou. Tentando execução direta novamente...")
                    time.sleep(3)
            else:
                healer.log("Não é possível corrigir automaticamente. Tentando novamente...")
                time.sleep(3)
        else:
            healer.log(f"Todas as {MAX_ATTEMPTS} tentativas falharam.")
            healer.attempts.append({
                "attempt": attempt,
                "error_type": "final_failure",
                "description": result.get("stderr", result.get("error", "Erro desconhecido"))[:300],
            })

    ended = datetime.now()
    duration = str(ended - started).split(".")[0]

    return {
        "success": last_result["success"] if last_result else False,
        "output": last_result.get("output", "") if last_result else "",
        "error": last_result.get("stderr", last_result.get("error", "")) if last_result else "Nenhuma tentativa executada",
        "attempts": len(healer.attempts) + (1 if last_result and last_result["success"] else 0),
        "attempt_details": healer.attempts,
        "healing_log": healer.get_full_log(),
        "duration": duration,
        "needs_confirmation": False,
    }


def _run_single_attempt(task: str, healer: SelfHealingMonitor, attempt: int) -> dict:
    """Executa uma única tentativa da tarefa."""

    # Método 1: OpenClaw CLI
    openclaw_bin = "openclaw"
    try:
        healer.log("Tentando via OpenClaw CLI...")
        proc = subprocess.run(
            [openclaw_bin, "--print", "--dangerously-skip-permissions",
             "-m", f"Execute esta tarefa e retorne o resultado: {task}"],
            capture_output=True, text=True, timeout=300
        )
        return {
            "success": proc.returncode == 0,
            "output": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
            "returncode": proc.returncode,
        }
    except FileNotFoundError:
        healer.log("OpenClaw CLI não encontrado, usando execução direta...")
    except subprocess.TimeoutExpired:
        healer.log("OpenClaw CLI timeout (5 min)")
        return {"success": False, "output": "", "stderr": "Timeout de 5 minutos excedido", "returncode": -1}

    # Método 2: Bash direto
    timeout_secs = 120 + (attempt * 30)  # Mais tempo a cada tentativa
    healer.log(f"Executando via bash (timeout: {timeout_secs}s)...")

    try:
        proc = subprocess.run(
            ["bash", "-c", task],
            capture_output=True, text=True, timeout=timeout_secs
        )
        return {
            "success": proc.returncode == 0,
            "output": proc.stdout.strip() or "(sem saída)",
            "stderr": proc.stderr.strip(),
            "returncode": proc.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "output": "", "stderr": f"Timeout de {timeout_secs}s excedido", "returncode": -1}
    except Exception as e:
        return {"success": False, "output": "", "stderr": str(e), "returncode": -1}


# ==================== REPORTS ====================

def build_success_report(task_desc, email_date, result) -> str:
    now = datetime.now().strftime("%d/%m/%Y %H:%M")
    attempts = result.get("attempts", 1)
    attempts_note = "" if attempts <= 1 else f"\n(Precisei de {attempts} tentativa(s) mas consegui!)"

    return f"""Oi Boss! Terminei o que você pediu. 👍

📌 Tarefa: {task_desc}
⏱️ Tempo: {result['duration']}
{attempts_note}
✅ O que foi feito:
{result['output'][:3000]}

Se precisar de mais alguma coisa, é só mandar!
— Agent OpenClaw
"""


def build_failure_report(task_desc, email_date, result) -> str:
    now = datetime.now().strftime("%d/%m/%Y %H:%M")

    # Formatar tentativas de forma legível
    attempts_text = ""
    for detail in result.get("attempt_details", []):
        attempts_text += f"\n  • Tentativa {detail['attempt']}: {detail.get('description', 'erro desconhecido')[:150]}"
        if detail.get("fix_applied"):
            attempts_text += f"\n    → Tentei: {detail['fix_applied']}"

    # Sugestão inteligente baseada no tipo de erro
    last_error = result.get("attempt_details", [{}])[-1] if result.get("attempt_details") else {}
    error_type = last_error.get("error_type", "unknown")

    suggestions = {
        "missing_module": "Tente me mandar a tarefa pedindo para instalar o módulo primeiro, depois executar.",
        "missing_command": "O programa necessário não está instalado. Me peça para instalar primeiro.",
        "permission_denied": "Preciso de permissões mais altas. Tente reformular incluindo 'sudo' se for seguro.",
        "connection_error": "Algum serviço parece estar offline. Verifique se está rodando e tente novamente.",
        "disk_full": "O disco está cheio. Libere espaço e me peça novamente.",
        "timeout": "A tarefa demora muito. Tente dividir em partes menores.",
        "syntax_error": "Há um erro no código/comando. Verifique a sintaxe e me envie novamente.",
    }
    suggestion = suggestions.get(error_type, "Tente reformular a tarefa de forma diferente.")

    return f"""Boss, tive um problema com a tarefa que você pediu. 😕

📌 Tarefa: {task_desc}
⏱️ Tempo gasto: {result['duration']}
🔄 Tentativas: {result.get('attempts', MAX_ATTEMPTS)}/{MAX_ATTEMPTS}

❌ O que aconteceu:
{result.get('error', 'Erro desconhecido')[:500]}

🔧 O que tentei para resolver:{attempts_text or ' Nenhuma correção automática disponível.'}

💡 Sugestão:
{suggestion}

Detalhes técnicos (se quiser ver):
{result.get('healing_log', '')[:1000]}

— Agent OpenClaw
"""


def build_blocked_report(task_desc) -> str:
    return f"""Boss, recebi sua tarefa mas precisei bloquear por segurança. ⚠️

📌 Tarefa: {task_desc}

🔒 Motivo:
O comando parece potencialmente destrutivo (pode apagar dados importantes ou afetar o sistema).

💡 O que fazer:
Se você tem certeza que é seguro, me mande de novo reformulando de uma forma mais específica.
Por exemplo, ao invés de "apaga tudo", me diga exatamente qual arquivo ou pasta quer remover.

— Agent OpenClaw
"""


# ==================== SEND REPORT ====================

def send_report(email_addr, password, boss_email, subject, report, message_id=None):
    msg = MIMEMultipart()
    msg["From"] = email_addr
    msg["To"] = boss_email
    msg["Subject"] = f"Re: {subject} [Relatório]"
    if message_id:
        msg["In-Reply-To"] = message_id
        msg["References"] = message_id
    msg.attach(MIMEText(report, "plain", "utf-8"))

    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(email_addr, password)
        server.sendmail(email_addr, boss_email, msg.as_string())
        server.quit()
        print(f"  ✅ Relatório enviado para {boss_email}")
        return True
    except Exception as e:
        print(f"  ❌ Falha ao enviar relatório: {e}")
        return False


# ==================== READ BOSS EMAIL ====================

def read_boss_email(email_addr, password, email_id, boss_email):
    """Lê email do Boss com validação de segurança."""
    mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
    mail.login(email_addr, password)
    mail.select("INBOX")

    st, data = mail.fetch(str(email_id).encode(), "(RFC822)")
    if st != "OK":
        mail.logout()
        return None

    msg = email_lib.message_from_bytes(data[0][1])

    # Extrair remetente
    from_raw = msg.get("From", "")
    decoded_parts = email_lib.header.decode_header(from_raw)
    from_str = ""
    for part, charset in decoded_parts:
        from_str += part.decode(charset or "utf-8", errors="replace") if isinstance(part, bytes) else part

    sender = from_str
    if "<" in sender:
        sender = sender.split("<")[1].split(">")[0]
    sender = sender.strip().lower()

    # SEGURANÇA: Validar que é do Boss
    if sender != boss_email.lower():
        print(f"\n🚫 SEGURANÇA: Email de {sender} NÃO é do Boss ({boss_email})!")
        mail.logout()
        return None

    # Extrair dados
    subject_raw = email_lib.header.decode_header(msg.get("Subject", ""))
    subject = ""
    for part, charset in subject_raw:
        subject += part.decode(charset or "utf-8", errors="replace") if isinstance(part, bytes) else part

    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                body = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
                break
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            body = payload.decode(msg.get_content_charset() or "utf-8", errors="replace")

    mail.logout()

    return {
        "subject": subject,
        "body": body.strip(),
        "date": msg.get("Date", ""),
        "message_id": msg.get("Message-ID", ""),
    }


# ==================== MAIN ====================

def main():
    parser = argparse.ArgumentParser(description="Task Executor V1.1 + Self-Healing")
    parser.add_argument("--email-id", required=True, help="ID do email do Boss")
    parser.add_argument("--dry-run", action="store_true", help="Simula sem executar")
    args = parser.parse_args()

    print("=" * 55)
    print("📧 Personal Email BollaNetwork V1.1 — Task Executor")
    print("=" * 55)

    config = load_db_config()
    email_addr, password, boss_email = get_credentials(config)

    # Ler email do Boss
    print(f"\n📧 Lendo email #{args.email_id} do Boss...")
    email_data = read_boss_email(email_addr, password, args.email_id, boss_email)
    if not email_data:
        print("❌ Email não encontrado ou remetente inválido.")
        sys.exit(1)

    task = email_data["body"]
    print(f"\n  📋 Tarefa: {task[:200]}")
    print(f"     Assunto: {email_data['subject']}")

    if args.dry_run:
        print("\n  🔍 DRY RUN — Não vai executar. Remove --dry-run para executar.")
        return

    # Registrar tarefa
    task_id = log_task(config, args.email_id, boss_email, task, "pending", attempt=0)
    print(f"  📝 Tarefa registrada: #{task_id}")

    # Executar com self-healing
    log_task(config, args.email_id, boss_email, task, "running", attempt=0)
    result = execute_with_healing(task, task_id or 0)

    # Atualizar banco
    final_status = "completed" if result["success"] else "failed"
    log_task(config, args.email_id, boss_email, task, final_status,
             result.get("output", "")[:2000], result.get("error", "")[:2000],
             attempt=result.get("attempts", 0))

    # Salvar healing log
    if result.get("healing_log"):
        healing_file = os.path.join(DATA_DIR, f"healing_{args.email_id}.log")
        with open(healing_file, "w") as f:
            f.write(result["healing_log"])

    # Construir e enviar relatório
    print("\n📋 Preparando relatório...")
    if result.get("needs_confirmation"):
        report = build_blocked_report(task)
    elif result["success"]:
        report = build_success_report(task, email_data["date"], result)
    else:
        report = build_failure_report(task, email_data["date"], result)

    print(report)
    print("\n📨 Enviando relatório ao Boss...")
    send_report(email_addr, password, boss_email, email_data["subject"],
                report, email_data.get("message_id"))

    # Marcar report como enviado
    try:
        if not is_supabase(config):
            conn = get_db_connection(config)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("UPDATE task_executions SET report_sent=TRUE WHERE email_id=%s",
                            (str(args.email_id),))
            conn.close()
        else:
            client = get_db_connection(config)
            client.table("task_executions").update({"report_sent": True}).eq("email_id", str(args.email_id)).execute()
    except Exception:
        pass

    print(f"\n{'✅' if result['success'] else '❌'} Tarefa {'concluída' if result['success'] else 'falhou'} — relatório enviado!")


if __name__ == "__main__":
    main()
