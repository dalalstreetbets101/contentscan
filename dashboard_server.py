import http.server
import socketserver
import json
import os
import subprocess
import urllib.parse
from datetime import datetime, timezone, timedelta

PORT = 8080
DIRECTORY = os.path.dirname(os.path.abspath(__file__))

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
            # Find python runtime
            python_path = r"C:\Users\mohdu\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
            if not os.path.exists(python_path):
                python_path = "python"
                
            script_path = os.path.join(DIRECTORY, "run_scan.py")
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
        with open(data_js_path, 'w', encoding='utf-8') as f:
            f.write(f"window.DSB_DATA = {json.dumps(data, indent=2, ensure_ascii=False)};\n")
        print(f"Successfully updated local data script: {data_js_path}")
    except Exception as e:
        print(f"Error updating data.js: {e}")

def main():
    # GitHub Actions owns the daily scan. Local requests remain manual.
    with socketserver.TCPServer(("127.0.0.1", PORT), DashboardHandler) as httpd:
        print(f"Local Access: http://localhost:{PORT}")
        httpd.serve_forever()

if __name__ == "__main__":
    main()
