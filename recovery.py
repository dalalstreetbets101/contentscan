"""Per-report local recovery and a durable daily request counter."""
import hashlib
import json
import os
import time
import tempfile
import urllib.error
from pathlib import Path


class Checkpoint:
    def __init__(self, root, date):
        folder=Path(root)/".verification"
        folder.mkdir(exist_ok=True)
        self.path=folder/(date+".json")
        self.data=json.loads(self.path.read_text(encoding="utf8")) if self.path.exists() else {
            "used":0,"passed":{},"responses":{},"retry_at":0}

    @staticmethod
    def digest(value):
        return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()

    def save(self):
        with tempfile.NamedTemporaryFile("w",dir=self.path.parent,delete=False,encoding="utf8") as file:
            json.dump(self.data,file,ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(file.name,self.path)

    @property
    def remaining(self):
        return 4-self.data["used"]

    def call(self,request,send):
        key=self.digest(request)
        if key in self.data["responses"]:
            print("Gemini: reused saved response (0 new calls)")
            return self.data["responses"][key]
        for attempt in range(2):
            if self.remaining<=0:
                raise SystemExit("Daily budget reached. Verification saved; publication withheld.")
            wait=self.data["retry_at"]-time.time()
            if wait>300:
                raise SystemExit("Provider cooldown active. Verification saved.")
            if wait>0:
                time.sleep(wait)
            self.data["used"]+=1
            self.save()
            print("Gemini requests today:", self.data["used"])
            try:
                result=send()
                json.loads(result)
            except OSError as exc:
                code=getattr(exc,"code",None)
                if code not in (None,429,500,502,503,504):
                    raise
                print("Gemini cooldown:", code or type(exc).__name__)
                headers=getattr(exc,"headers",None) or {}
                delay=headers.get("Retry-After","")
                self.data["retry_at"]=time.time()+(max(10,int(delay)) if delay.isdigit() else 15*(2**attempt))
                self.save()
                if attempt or code==429:
                    raise
                continue
            self.data["retry_at"]=0
            self.data["responses"][key]=result
            self.save()
            return result
