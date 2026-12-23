import datetime
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import auto_compile_api as app
import daily_guard as guard
from test_source_check import example


class DailyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.day = datetime.datetime.now(guard.IST).date().isoformat()
        self.report = example()[1].replace(datetime.date.today().isoformat(),self.day)
        self.report = self.report.replace("TOP 5 BUSINESS STORIES", "TOP 5 BUSINESS STORIES")
        # Older fixture omits optional business Category. Add it for the current format.
        begin, end = self.report.split("TOP 5 BUSINESS STORIES")
        business, evergreen = end.split("TOP 5 EVERGREEN FACTS")
        if "Category:" not in business:
            business = business.replace("Source:","Category: IPO\\n\\nSource:")
        self.report = begin+"TOP 5 BUSINESS STORIES"+business+"TOP 5 EVERGREEN FACTS"+evergreen

    def write(self, directory):
        folder = self.root/directory
        folder.mkdir()
        path = folder/f"report_{self.day}.md"
        path.write_text(self.report,encoding="utf8")
        return path

    def reuse(self, directory):
        self.write(directory)
        with (patch.object(app,"DIRECTORY",str(self.root)),patch.object(app,"compile_today") as compiler,
              patch.object(guard.subprocess,"run") as scanner,patch.object(app.urllib.request,"urlopen") as gemini):
            app.main(scan=True)
            compiler.assert_not_called()
            scanner.assert_not_called()
            gemini.assert_not_called()

    def test_complete(self): self.reuse("reports")
    def test_manual(self): self.reuse("manual-review")

    def test_incomplete(self):
        path=self.write("reports")
        path.write_text(self.report.replace("QUESTION:", "Missing:",1),encoding="utf8")
        with patch.object(app,"compile_today") as compiler, patch.object(app,"DIRECTORY",str(self.root)):
            app.main()
            compiler.assert_called_once_with(self.day)

    def test_process_lock(self):
        child = "import daily_guard as g,sys;g.run_once(sys.argv[1],lambda d:sys.exit(17))"
        def active(day):
            result=subprocess.run([sys.executable,"-c",child,str(self.root)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn("already active",result.stdout)
        guard.run_once(self.root,active)
        result=subprocess.run([sys.executable,"-c",child,str(self.root)])
        self.assertEqual(result.returncode,17)
