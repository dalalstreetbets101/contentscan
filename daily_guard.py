"""Serialize daily scans and reuse complete editorial reports."""
import datetime
import errno
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
SECTIONS = ["TOP 5 BREAKING NEWS", "TOP 5 BUSINESS STORIES", "TOP 5 EVERGREEN FACTS",
            "TODAY'S TOP 3 PRIORITY POSTS"]


def complete(path, day):
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf8").strip()
    if not text.startswith(f"DAILY CONTENT REPORT\n\nDate: {day}\n"):
        return False
    parts = re.split("(?m)^(" + "|".join(map(re.escape, SECTIONS)) + ")$", text)
    if parts[1::2] != SECTIONS:
        return False
    urls = set()
    titles = set()
    for section, body in enumerate(parts[2:7:2]):
        entries = re.split(r"(?m)^([1-5])\. ", body)
        if entries[1::2] != list("12345"):
            return False
        for block in entries[2::2]:
            title = block.splitlines()[0].rstrip(" -")
            titles.add(title)
            fields = ["Source:", "Why it matters:", "Caption Hook:", "Suggested Thumbnail:",
                      "Virality Score:", "ENGAGEMENT TRIGGER:", "QUESTION:",
                      "1 line Summary:" if section == 2 else "1 Line Summary:"]
            fields += ["Headline :", "Why people care:"] if section == 2 else ["Category:"]
            if any(not re.search("^"+re.escape(label)+r"[ \t]+\S", block, re.M) for label in fields):
                return False
            links = re.findall(r"(?m)^Source URL: (https?://\S+)$", block)
            if len(links) != 1:
                return False
            url = urlsplit(links[0])
            if not url.hostname or not url.path.strip("/"):
                return False
            urls.add(links[0])
    picks = parts[-1].strip().splitlines()
    return (len(urls)==len(titles)==15 and len(picks)==3
            and all(line.startswith(f"{i}. ") for i,line in enumerate(picks,1))
            and len({line[3:] for line in picks} & titles)==3)


def run_once(root, compile_today, scan=False):
    root = Path(root)
    day = datetime.datetime.now(IST).date().isoformat()
    folder = root/".verification"
    folder.mkdir(exist_ok=True)
    with (folder/"daily.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            print("Daily run already active. Gemini requests: 0")
            return
        for directory in ("reports", "manual-review"):
            target = root/directory/f"report_{day}.md"
            if complete(target, day):
                print(f"Reusing {target}. New Gemini requests: 0")
                return
        if scan:
            subprocess.run([sys.executable, str(root/"run_scan.py")], cwd=root, check=True)
        return compile_today(day)
