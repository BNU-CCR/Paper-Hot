"""Exercise the workflow encryption command offline with a synthetic database."""

import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import unittest

import yaml

from backend.scripts.pull_cloud_database import make_recipient, verify_snapshot


@unittest.skipUnless(shutil.which("openssl") and shutil.which("bash"), "OpenSSL 3 and Bash required")
class DatabaseExportTests(unittest.TestCase):
    def test_encrypted_round_trip_and_tampering(self):
        if not subprocess.check_output(["openssl", "version"]).startswith(b"OpenSSL 3"):
            self.skipTest("OpenSSL 3 required")
        root = Path(__file__).resolve().parents[2]
        workflow = yaml.safe_load((root / ".github/workflows/export-database.yml").read_text())
        steps = workflow["jobs"]["export"]["steps"]
        self.assertEqual(steps[-1]["with"]["path"], "${{ runner.temp }}/papers.cms")
        self.assertEqual(steps[-1]["with"]["retention-days"], 1)
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            artifact = tmp / "artifact"
            artifact.mkdir()
            original = tmp / "backend/data/papers.db"
            original.parent.mkdir(parents=True)
            with sqlite3.connect(original) as db:
                db.execute("CREATE TABLE papers (id INTEGER PRIMARY KEY, title TEXT)")
                db.execute("INSERT INTO papers VALUES (1, 'mock paper')")
            env = {**os.environ, "RECIPIENT": make_recipient(tmp), "RUNNER_TEMP": str(artifact)}
            subprocess.run(["bash", "-c", steps[1]["run"]], cwd=tmp, env=env, check=True)
            snapshot = verify_snapshot(tmp)
            self.assertEqual(snapshot.read_bytes(), original.read_bytes())
            snapshot.unlink()
            cms = artifact / "papers.cms"
            data = cms.read_bytes()
            cms.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
            with self.assertRaises(subprocess.CalledProcessError):
                verify_snapshot(tmp)
            self.assertFalse(snapshot.exists())
