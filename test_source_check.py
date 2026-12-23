import json
import tempfile
import unittest
import report_format as fmt
import urllib.error
from pathlib import Path
from unittest.mock import patch, MagicMock

import auto_compile_api as app
import source_check as sc
import precheck
import recovery
import verify_audit


def example():
    rows, reviews = {}, []
    sections = ["TOP 5 BREAKING NEWS","TOP 5 BUSINESS STORIES","TOP 5 EVERGREEN FACTS"]
    report = ["DAILY CONTENT REPORT","Date: "+app.datetime.date.today().isoformat()]
    for i in range(15):
        name = "Example"+chr(65+i)
        if not i%5:
            report.append(sections[i//5])
        title = name+" files IPO papers"
        url = "https://first.org/news/"+name
        x = name+" files draft IPO documents with the regulator."
        y = "Regulatory records show "+name+" filed its IPO documents."
        rows[url] = dict(title=x,text=x,url=url,publisher="First",
                         second=dict(title=y,text=y,publisher="Second",url="https://second.org/story/"+name))
        reviews.append(dict(id=i+1,india=i%5<(3 if i<10 else 2),ok=True,quotes=[x,y]))
        report.append(str(i%5+1)+". "+title+(" -" if i<5 else "-"))
        if i<10:
            report.append("Category: IPO")
        if i>=10:
            report.append("Headline : "+title)
        report.extend(["Source: First","Why it matters: "+x,("1 Line Summary: " if i<10 else "1 line Summary: ")+x])
        if i>=10:
            report.append("Why people care: "+x)
        report.extend(["Caption Hook: "+title,"Suggested Thumbnail: IPO PAPERS FILED",
                       "Virality Score: 85/100","ENGAGEMENT TRIGGER: "+title,
                       "QUESTION: Would you follow "+name+"?","Source URL: "+url])
        if i%5==4:
            report.append("---")
    report.append("TODAY'S TOP 3 PRIORITY POSTS")
    report.append("\n".join(str(j+1)+". Example"+chr(65+j)+" files IPO papers" for j in range(3)))
    return rows, "\n\n".join(report), reviews


class Tests(unittest.TestCase):
    def test_conflicts(self):
        for x,y in [("Sensex falls 426 points Nifty 50","Sensex falls 446 points Nifty 50"),
                    ("ABB bags Rs 271 crore order","BEML bags Rs 284 crore order"),
                    ("Acko IPO files draft","Acko IPO approved"),
                    ("Acko raises $20 million","Acko raises $25 million")]:
            self.assertFalse(sc.compatible(dict(title=x),dict(title=y)))

    def test_copies(self):
        a = dict(text="Long source text "*10,publisher="Hindu",url="https://a.org/a")
        b = dict(a,publisher="BusinessLine",url="https://b.org/b")
        self.assertFalse(sc.separate(a,b))
        b["publisher"]="CNBC"
        self.assertFalse(sc.independent(a,b))
        b["text"]="Reuters news release "+("another report "*10)
        a["text"]="Reuters "+a["text"]
        self.assertFalse(sc.independent(a,b))

    def test_claims(self):
        items,text,_ = example()
        for old,new in [("IPO papers","IPO approval"),("Caption Hook: ","Caption Hook: $20 million "),
                        ("first.org/news/ExampleA","wrong.org/"),("Source: First","Source: Unknown")]:
            self.assertTrue(sc.check_draft(text.replace(old,new,1),items)[0])

    def test_review(self):
        items,text,review=example()
        errors,records=sc.check_draft(text,items)
        self.assertFalse(errors)
        self.assertFalse(sc.check_review(records,review))
        self.assertTrue(sc.check_review(records,review[:-1]))
        review[0]["india"]=False
        self.assertTrue(sc.check_review(records,review))
        review[0]["india"]=True
        review[0]["quotes"][1]="An invented quote that does not appear in this article."
        self.assertTrue(sc.check_review(records,review))

    def run_case(self,case):
        items,text,review=example()
        def response(body):
            mock=MagicMock()
            mock.__enter__.return_value.read.return_value=json.dumps({"candidates":[
                {"finishReason":"STOP","content":{"parts":[{"text":body}]}}]}).encode()
            return mock
        bad=[dict(r,ok=r["id"]!=1) for r in review]
        stories = []
        for i, row in enumerate(items.values()):
            if not review[i]["india"]:
                row["second"]["publisher"]="CNBC"
            name="Example"+chr(65+i)
            title=name+" files IPO papers"
            stories.append(dict(title=title,category="IPO",headline=title,why=row["title"],
                                summary=row["title"],care=row["title"],hook=title,
                                thumbnail="IPO PAPERS FILED",score=85,trigger=title,
                                question="Would you follow "+name+"?"))
        for i in range(10,15):
            title=stories[i]["title"]
            text=text.replace(". "+title+"-", ". Topic- "+title+"-")
        backup=case in ("retry","wrong_section","wrong_region","bad_backup","generic")
        if backup:
            old=list(items)[0]
            india=case!="wrong_region"
            name="ReserveCo"
            x="ReserveCo files draft IPO documents with the regulator."
            y="Regulatory records show ReserveCo filed its IPO documents."
            items[old+"other"]=dict(items[old],url=old+"other",title=x,text=x,
                second=dict(items[old]["second"],url="https://second.org/new",title=y,text=y,
                            publisher="Second" if india else "CNBC"))
            bad=[dict(r,ok=r["id"]!=(6 if case=="wrong_section" else 1)) for r in review]
            bad.append(dict(id=16,india=india,ok=case!="bad_backup",quotes=[x,y]))
            stories.append({k:v.replace("ExampleA",name) if isinstance(v,str) else v
                            for k,v in stories[0].items()})
            text=text.replace(old,old+"other").replace("ExampleA",name).replace("first.org/news/ReserveCoother","first.org/news/ExampleAother")
            if case=="generic":
                stories[0]["title"]="Corporate Market Update"
                bad[0]["ok"]=True
        calls=[response(json.dumps(stories)),response(json.dumps(bad if backup or case=="reuse" else review))]
        screening = [dict(id=i+1,a=0,b=0,india=r["second"]["publisher"]!="CNBC",
                          fact=r["title"],evergreen=True,lesson=r["title"]+" illustrates the IPO filing process for investors",event="event "+str(i)) for i,r in enumerate(items.values())]
        if case in ("audit503","auditbroken","missing_url"):
            calls[1]=response("broken") if case=="auditbroken" else urllib.error.HTTPError("test",503,"busy",{},None)
            calls.append(urllib.error.HTTPError("test",503,"busy",{},None))
            if case=="missing_url":
                first=next(iter(items))
                items[first]["url"]="https://first.org/"
        calls.insert(0,response(json.dumps(screening)))
        if case=="quota":
            calls=[urllib.error.HTTPError("test",429,"quota",{},None)]*2
        if case=="short":
            items.popitem()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/".agents").mkdir()
            (root/".agents/AGENTS.md").write_text("test")
            with (patch.object(app,"DIRECTORY",folder),patch.object(app,"load_env",return_value={"GEMINI_API_KEY":"test"}),
                  patch.object(sc,"collect",return_value=items),patch.object(app.urllib.request,"urlopen",side_effect=calls) as api,
                  patch.object(app.subprocess,"run") as publish):
                if case in ("audit503","auditbroken","wrong_section","wrong_region","bad_backup","reuse"):
                    app.main()
                    report=next((root/"manual-review").glob("*.md"))
                    if case in ("audit503","auditbroken","reuse"):
                        self.assertEqual(report.read_text(encoding="utf8"),text)
                    self.assertEqual(report.read_text(encoding="utf8").count("Source URL:"),15)
                    self.assertEqual(len(json.loads(report.with_suffix(".json").read_text())["stories"]),15)
                    publish.assert_not_called()
                elif case in ("quota","short","reuse","wrong_section","wrong_region","bad_backup","missing_url"):
                    with self.assertRaises(SystemExit):
                        app.main()
                    self.assertFalse((root/"reports").exists())
                    self.assertFalse((root/"history.json").exists())
                    publish.assert_not_called()
                else:
                    app.main()
                    publish.assert_called_once()
                    self.assertEqual(next((root/"reports").glob("*.md")).read_text(),text)
                    self.assertEqual(len(json.loads((root/"history.json").read_text())),15)
                self.assertEqual(api.call_count,{"short":0,"quota":2,"audit503":4,"missing_url":4}.get(case,3))
                for call in api.call_args_list:
                    payload=json.loads(call.args[0].data)
                    self.assertNotIn("tools",payload)
                    self.assertEqual(payload["generationConfig"]["responseMimeType"],"application/json")
                if case in ("success","retry","reuse"):
                    writing=json.loads(api.call_args_list[1].args[0].data)
                    if backup:
                        self.assertIn("exact keys", writing["contents"][0]["parts"][0]["text"])
                    else:
                        self.assertIn("responseSchema",writing["generationConfig"])
                    self.assertIn("evidence editor",json.loads(api.call_args_list[0].args[0].data)["contents"][0]["parts"][0]["text"])

    def test_format(self): self.run_case("success")
    def test_short(self): self.run_case("short")
    def test_quota(self): self.run_case("quota")
    def test_retry(self): self.run_case("retry")

    def test_reuse(self): self.run_case("reuse")


    def test_technical_and_financial_units(self):
        self.assertFalse(sc.figures("3D 5G B2B D2C"))
        self.assertEqual(sc.figures("Rs 500 crore"),sc.figures("INR 500 cr"))
        self.assertNotEqual(sc.figures("USD 5 million"),sc.figures("USD 5 billion"))
        self.assertFalse(sc.supported("Acko uses 5G",dict(title="Acko technology",text="uses 3G")))

    def test_event_stage(self):
        for claim in ("Acko approved","Acko completed","Acko raised"):
            self.assertFalse(sc.supported(claim,dict(title="Acko files",text="awaiting approval")))
        self.assertTrue(sc.supported("Acko approved",dict(title="Acko cleared",text="green light")))
        self.assertFalse(sc.supported("Acko approved",dict(title="Acko filing",text="not approved")))

    def test_repeat_event(self):
        def event(x,y):
            return {"evidence":{"title":x,"second":{"title":y}}}
        self.assertEqual(sc.duplicate_events([event("FTC sues Roblox","Roblox lawsuit"),
                                             event("States sue Roblox","FTC accuses Roblox"),
                                             event("FTC sues Other","Other lawsuit")]),[1])

    def test_screen_before_writing(self):
        items,_,_=example()
        row=next(iter(items.values()))
        valid=dict(id=1,a=0,b=0,event="ExampleA IPO",india=True,fact=row["title"])
        self.assertEqual(len(precheck.screen(items,[valid,valid])),1)
        for bad in (dict(valid,a=-1),dict(valid,b=99),dict(valid,india="True"),
                    dict(valid,fact="ExampleA approved the IPO"),dict(valid,fact="ExampleA files USD 500 million IPO")):
            self.assertFalse(precheck.screen(items,[bad]))

    def test_no_unscreened_backups(self):
        items,_,_=example()
        first=next(iter(items.values()))
        accepted=precheck.screen(items,[dict(id=1,a=0,b=0,event="IPO",india=True,fact=first["title"])])
        with self.assertRaises(ValueError):
            fmt.plan(accepted)

    def test_persistent_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            state=recovery.Checkpoint(folder,"2026-12-23")
            for i in range(4):
                state.call(i,lambda:"[]")
            resumed=recovery.Checkpoint(folder,"2026-12-23")
            self.assertEqual(resumed.call(0,None),"[]")
            with self.assertRaises(SystemExit):
                resumed.call(4,None)

    def test_delayed_recovery(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(recovery.time,"sleep") as sleep:
            state=recovery.Checkpoint(folder,"test")
            send=MagicMock(side_effect=[urllib.error.HTTPError("test",503,"busy",{},None),"[]"])
            self.assertEqual(state.call("review",send),"[]")
            sleep.assert_called_once()
            self.assertEqual(state.remaining,2)
            self.assertEqual(recovery.Checkpoint(folder,"test").call("review",None),"[]")

    def test_partial_resume(self):
        items,text,review=example()
        _,records=sc.check_draft(text,items)
        with tempfile.TemporaryDirectory() as folder:
            state=recovery.Checkpoint(folder,"day")
            verify_audit.audit(records,lambda *args:json.dumps(review),"writer",state)
            saved=recovery.Checkpoint(folder,"day")
            self.assertEqual(verify_audit.audit(records,None,"writer",saved),review)
            records[3]["story"]+=" revised"
            api=MagicMock(return_value=json.dumps([review[3]]))
            verify_audit.audit(records,api,"writer",saved)
            self.assertEqual(len(json.loads(api.call_args.args[0].splitlines()[-1])),1)

    def test_mismatch(self):
        self.assertTrue(verify_audit.mismatched(dict(verified_fact="Example breached expense limits",
            title="Example expense breach",second=dict(title="Example awaits IPO"),support=["expenses","IPO"])))

    def test_wrong_section(self): self.run_case("wrong_section")
    def test_wrong_region(self): self.run_case("wrong_region")
    def test_bad_backup(self): self.run_case("bad_backup")
    def test_generic(self): self.run_case("generic")

    def test_manual_after_503(self): self.run_case("audit503")
    def test_manual_after_bad_json(self): self.run_case("auditbroken")
    def test_missing_article_hold(self): self.run_case("missing_url")
