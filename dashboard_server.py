import http.server
import socketserver
import json
import os
import subprocess
import tempfile
import threading
import time
import urllib.parse
from datetime import datetime, timezone, timedelta

PORT = 8080
DIRECTORY = os.path.dirname(os.path.abspath(__file__))
SCAN_LOCK = threading.Lock()


def get_python_path():
    python_path = r"C:\Users\mohdu\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
    return python_path if os.path.exists(python_path) else "python"


def get_today_ist():
    return (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")

class DashboardHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIRECTORY, **kwargs)

    def allowed(self):
        hosts = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
        host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin")
        if (host not in hosts or self.headers.get("Sec-Fetch-Site") == "cross-site"
                or (origin is not None and origin != "http://" + host)
                or (self.command == "POST" and not origin)):
            self.send_error(403)
            return False
        return True

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        super().end_headers()

    def static_allowed(self):
        path = urllib.parse.urlsplit(self.path).path
        if path not in {"/", "/index.html", "/data.js", "/favicon.ico", "/favicon.png"} or not self.path.startswith("/") or self.path.startswith("//"):
            self.send_error(404)
            return False
        self.path = "/index.html" if path == "/" else path
        return True

    def do_HEAD(self):
        if self.allowed() and self.static_allowed():
            super().do_HEAD()

    def do_GET(self):
        if not self.allowed():
            return
        if self.path == "/api/data":
            self.handle_get_data()
        elif self.static_allowed():
            super().do_GET()

    def do_POST(self):
        if not self.allowed():
            return
        parsed_url = urllib.parse.urlparse(self.path)
        if parsed_url.path == '/api/scan':
            self.handle_run_scan()
        elif parsed_url.path == '/api/distribute':
            self.handle_run_distribute()
        elif parsed_url.path == '/api/save_env':
            self.handle_save_env()
        else:
            self.send_error(404, "Endpoint not found")

    def handle_get_data(self):
        data = {
            "status": "ready",
            "cron_time": "6:00 PM IST (Daily)",
            "env_status": {},
            "candidates": [],
            "history": [],
            "latest_report": ""
        }

        # 1. Check ENV status (which variables are configured)
        env_keys = ["NOTION_TOKEN", "NOTION_DATABASE_ID", "GOOGLE_DOCS_FOLDER_ID", "GOOGLE_SHEETS_SPREADSHEET_ID"]
        env_file = os.path.join(DIRECTORY, ".env")
        if os.path.exists(env_file):
            with open(env_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            for line in lines:
                if '=' in line and not line.strip().startswith('#'):
                    k, v = line.split('=', 1)
                    k = k.strip()
                    v = v.strip()
                    if k in env_keys:
                        data["env_status"][k] = {
                            "configured": len(v) > 0,
                            "masked": v[:4] + "..." + v[-4:] if len(v) > 8 else "****"
                        }
        
        for k in env_keys:
            if k not in data["env_status"]:
                data["env_status"][k] = {"configured": False, "masked": ""}

        # 2. Read candidates.json
        candidates_file = os.path.join(DIRECTORY, "candidates.json")
        if os.path.exists(candidates_file):
            try:
                with open(candidates_file, 'r', encoding='utf-8') as f:
                    data["candidates"] = json.load(f)
            except Exception as e:
                data["candidates_error"] = str(e)

        # 3. Read history.json
        history_file = os.path.join(DIRECTORY, "history.json")
        if os.path.exists(history_file):
            try:
                with open(history_file, 'r', encoding='utf-8') as f:
                    data["history"] = json.load(f)
            except Exception as e:
                data["history_error"] = str(e)

        # 4. Read latest report
        reports_dir = os.path.join(DIRECTORY, "reports")
        if os.path.exists(reports_dir):
            files = [f for f in os.listdir(reports_dir) if f.startswith("report_") and f.endswith(".md")]
            if files:
                files.sort(reverse=True)
                latest_report_file = os.path.join(reports_dir, files[0])
                try:
                    with open(latest_report_file, 'r', encoding='utf-8') as f:
                        data["latest_report"] = f.read()
                        data["latest_report_name"] = files[0]
                except Exception as e:
                    data["latest_report_error"] = str(e)

        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode('utf-8'))

    def handle_run_scan(self):
        try:
            with SCAN_LOCK:
                python_path = get_python_path()
                scan_script = os.path.join(DIRECTORY, "run_scan.py")
                result = subprocess.run([python_path, scan_script], cwd=DIRECTORY, capture_output=True, text=True, check=True)
                stdout = result.stdout
                stderr = result.stderr

                today_str = get_today_ist()
                today_report = os.path.join(DIRECTORY, "reports", f"report_{today_str}.md")
                if not os.path.exists(today_report):
                    compile_script = os.path.join(DIRECTORY, "auto_compile_api.py")
                    comp = subprocess.run([python_path, compile_script], cwd=DIRECTORY, capture_output=True, text=True)
                    stdout += "\n" + comp.stdout
                    stderr += ("\n" + comp.stderr) if comp.stderr else ""
                    if comp.returncode != 0:
                        raise subprocess.CalledProcessError(comp.returncode, compile_script, output=stdout, stderr=stderr)

                response = {
                    "success": True,
                    "stdout": stdout,
                    "stderr": stderr
                }
        except subprocess.CalledProcessError as e:
            response = {
                "success": False,
                "error": f"Process exited with code {e.returncode}",
                "stdout": e.stdout,
                "stderr": e.stderr
            }
        except Exception as e:
            response = {
                "success": False,
                "error": str(e)
            }

        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(response).encode('utf-8'))

    def handle_run_distribute(self):
        try:
            # Find python runtime
            python_path = r"C:\Users\mohdu\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
            if not os.path.exists(python_path):
                python_path = "python"
                
            script_path = os.path.join(DIRECTORY, "distribute_report.py")
            result = subprocess.run([python_path, script_path], capture_output=True, text=True, check=True)
            
            response = {
                "success": True,
                "stdout": result.stdout,
                "stderr": result.stderr
            }
        except subprocess.CalledProcessError as e:
            response = {
                "success": False,
                "error": f"Process exited with code {e.returncode}",
                "stdout": e.stdout,
                "stderr": e.stderr
            }
        except Exception as e:
            response = {
                "success": False,
                "error": str(e)
            }

        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(response).encode('utf-8'))

    def handle_save_env(self):
        content_length = int(self.headers['Content-Length'])
        post_data = self.rfile.read(content_length).decode('utf-8')
        try:
            params = json.loads(post_data)
            keys = {"NOTION_TOKEN", "NOTION_DATABASE_ID", "GOOGLE_DOCS_FOLDER_ID", "GOOGLE_SHEETS_SPREADSHEET_ID", "GEMINI_API_KEY"}
            if not isinstance(params, dict) or any(
                k not in keys or not isinstance(v, str) or not v.isprintable() and v
                for k, v in params.items()
            ):
                raise ValueError("Invalid setting")
            
            # Read current env to preserve comments or other keys
            env_file = os.path.join(DIRECTORY, ".env")
            current_env = {}
            if os.path.exists(env_file):
                with open(env_file, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                for line in lines:
                    if '=' in line and not line.strip().startswith('#'):
                        k, v = line.split('=', 1)
                        current_env[k.strip()] = v.strip()
            
            # Merge new params
            for k, v in params.items():
                current_env[k] = v
                
            # Write back
            with open(env_file, 'w', encoding='utf-8') as f:
                f.write("# Generated by DSB Command Center\n")
                for k, v in current_env.items():
                    f.write(f"{k}={v}\n")
            
            # Update local data.js script for file:// protocol support
            update_data_js()
                    
            response = {"success": True}
        except Exception as e:
            response = {"success": False, "error": str(e)}

        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(response).encode('utf-8'))

def update_data_js():
    import json
    directory = DIRECTORY
    data = {
        "status": "ready",
        "cron_time": "6:00 PM IST (Daily)",
        "env_status": {},
        "candidates": [],
        "history": [],
        "latest_report": "",
        "latest_report_name": ""
    }
    
    # Read Env Status
    env_keys = ["NOTION_TOKEN", "NOTION_DATABASE_ID", "GOOGLE_DOCS_FOLDER_ID", "GOOGLE_SHEETS_SPREADSHEET_ID"]
    env_file = os.path.join(directory, ".env")
    if os.path.exists(env_file):
        try:
            with open(env_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            for line in lines:
                if '=' in line and not line.strip().startswith('#'):
                    k, v = line.split('=', 1)
                    k = k.strip()
                    v = v.strip()
                    if k in env_keys:
                        data["env_status"][k] = {
                            "configured": len(v) > 0,
                            "masked": v[:4] + "..." + v[-4:] if len(v) > 8 else "****"
                        }
        except Exception:
            pass
            
    for k in env_keys:
        if k not in data["env_status"]:
            data["env_status"][k] = {"configured": False, "masked": ""}
            
    # Read candidates.json
    candidates_file = os.path.join(directory, "candidates.json")
    if os.path.exists(candidates_file):
        try:
            with open(candidates_file, 'r', encoding='utf-8') as f:
                data["candidates"] = json.load(f)
        except Exception:
            pass
            
    # Read history.json
    history_file = os.path.join(directory, "history.json")
    if os.path.exists(history_file):
        try:
            with open(history_file, 'r', encoding='utf-8') as f:
                data["history"] = json.load(f)
        except Exception:
            pass
            
    # Read latest report
    reports_dir = os.path.join(directory, "reports")
    if os.path.exists(reports_dir):
        try:
            files = [f for f in os.listdir(reports_dir) if f.startswith("report_") and f.endswith(".md")]
            if files:
                files.sort(reverse=True)
                latest_report_file = os.path.join(reports_dir, files[0])
                with open(latest_report_file, 'r', encoding='utf-8') as f:
                    data["latest_report"] = f.read()
                    data["latest_report_name"] = files[0]
        except Exception:
            pass
            
    data_js_path = os.path.join(directory, "data.js")
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory, delete=False) as tf:
            tf.write(f"window.DSB_DATA = {json.dumps(data, indent=2, ensure_ascii=False)};\n")
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tf.name, data_js_path)
        print(f"Successfully updated local data script: {data_js_path}")
    except Exception as e:
        print(f"Error updating data.js: {e}")


def git_non_interactive_env():
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    return env


def sync_from_remote():
    try:
        git_env = git_non_interactive_env()
        subprocess.run(["git", "fetch", "origin"], cwd=DIRECTORY, env=git_env, capture_output=True, text=True, timeout=30)
        behind = subprocess.run(["git", "rev-list", "--count", "HEAD..origin/main"], cwd=DIRECTORY, env=git_env, capture_output=True, text=True)
        if not (behind.returncode == 0 and behind.stdout.strip().isdigit() and int(behind.stdout.strip()) > 0):
            return
        # Allow fast-forward sync even if only auto-generated snapshot files were modified by a failed local scan
        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=DIRECTORY, env=git_env, capture_output=True, text=True)
        auto_files = {"candidates.json", "data.js", "last_scan_date.txt", "history.json"}
        dirty_files = {line[3:].strip() for line in status.stdout.splitlines() if line.strip()}
        if dirty_files - auto_files:
            print(f"[AutoSync] Skipping pull; non-generated files dirty: {dirty_files - auto_files}")
            return
        if dirty_files:
            subprocess.run(["git", "checkout", "--", *sorted(dirty_files)], cwd=DIRECTORY, env=git_env, capture_output=True)
        res = subprocess.run(["git", "merge", "--ff-only", "origin/main"], cwd=DIRECTORY, env=git_env, capture_output=True, text=True)
        if res.returncode == 0:
            print(f"[AutoSync] Pulled latest reports from origin/main at {get_today_ist()}")
            update_data_js()
    except Exception as e:
        print(f"[AutoSync] Remote sync skipped: {e}")


def start_auto_sync():
    def loop():
        last_attempt_ts = 0.0
        time.sleep(3)
        while True:
            try:
                sync_from_remote()
                now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
                today_str = now_ist.strftime("%Y-%m-%d")
                today_report = os.path.join(DIRECTORY, "reports", f"report_{today_str}.md")
                past_window = (now_ist.hour > 18) or (now_ist.hour == 18 and now_ist.minute >= 15)

                if past_window and not os.path.exists(today_report) and (time.time() - last_attempt_ts) > 1800:
                    last_attempt_ts = time.time()
                    with SCAN_LOCK:
                        sync_from_remote()
                        if not os.path.exists(today_report):
                            print(f"[AutoSync] Report for {today_str} missing after 6:15 PM IST. Running local fallback compile + Notion publish...")
                            python_path = get_python_path()
                            res = subprocess.run([python_path, os.path.join(DIRECTORY, "auto_compile_api.py"), "--scan"], cwd=DIRECTORY, capture_output=True, text=True)
                            if res.returncode == 0 and os.path.exists(today_report):
                                with open(os.path.join(DIRECTORY, "last_scan_date.txt"), "w", encoding="utf-8") as lf:
                                    lf.write(today_str)
                                update_data_js()
                                git_env = git_non_interactive_env()
                                subprocess.run(["git", "add", "reports/", "candidates.json", "history.json", "data.js", "last_scan_date.txt"], cwd=DIRECTORY, env=git_env, capture_output=True)
                                subprocess.run(["git", "commit", "-m", "Auto: Local fallback daily report update [skip ci]"], cwd=DIRECTORY, env=git_env, capture_output=True)
                                subprocess.run(["git", "pull", "--rebase", "--autostash", "origin", "main"], cwd=DIRECTORY, env=git_env, capture_output=True)
                                subprocess.run(["git", "push", "origin", "main"], cwd=DIRECTORY, env=git_env, capture_output=True)
                                print(f"[AutoSync] Local fallback completed and synced for {today_str}.")
                            else:
                                print(f"[AutoSync] Fallback compile ended with code {res.returncode}: {res.stdout[-400:]} {res.stderr[-400:]}")
            except Exception as e:
                print(f"[AutoSync] Loop error: {e}")
            time.sleep(900)

    threading.Thread(target=loop, daemon=True).start()


class ThreadingDashboardServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    start_auto_sync()
    with ThreadingDashboardServer(("127.0.0.1", PORT), DashboardHandler) as httpd:
        print(f"Local Access: http://localhost:{PORT}")
        httpd.serve_forever()

if __name__ == "__main__":
    main()
