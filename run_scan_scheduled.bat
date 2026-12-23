@echo off
cd /d "d:\ANTIGRAVITY Stock REPORT\Page Content Scans"
"C:\Users\mohdu\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" auto_compile_api.py --scan > task_log.log 2>&1

