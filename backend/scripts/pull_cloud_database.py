"""Fetch a private snapshot of Paper HOT's Actions cache. Run from the repo root."""

import base64
import gzip
import hashlib
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time


def run(*args, **kwargs):
    return subprocess.check_output(args, **kwargs)


def make_recipient(tmp: Path) -> str:
    """Send only the public certificate to Actions. The key stays in tmp."""
    run("openssl", "req", "-x509", "-newkey", "rsa:3072", "-noenc",
        "-subj", "/CN=Paper-HOT-local-snapshot", "-days", "1",
        "-keyout", tmp / "key.pem", "-out", tmp / "recipient.pem", stderr=subprocess.PIPE)
    public = run("openssl", "x509", "-in", tmp / "recipient.pem", "-outform", "DER")
    return base64.b64encode(public).decode("ascii")


def download(tmp: Path, recipient: str) -> str:
    url = run("gh", "workflow", "run", "export-database.yml", "--ref", "main",
              "-f", f"recipient={recipient}", text=True).strip()
    print(url, flush=True)
    match = re.search(r"/actions/runs/(\d+)", url)
    if not match:
        raise RuntimeError("Expected a workflow run URL. Use a current GitHub CLI.")
    run_id = match.group(1)
    for _ in range(120):
        time.sleep(10)
        try:
            result = run("gh", "run", "view", run_id, "--json", "status,conclusion",
                         "--jq", 'if .status == "completed" then .conclusion else "waiting" end',
                         text=True, timeout=30).strip()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            continue
        if result == "success":
            for attempt in range(3):
                dest = tmp / f"download-{attempt}"
                try:
                    run("gh", "run", "download", run_id, "-n", f"encrypted-database-{run_id}",
                        "-D", dest, timeout=120)
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                    if attempt == 2:
                        raise
                    time.sleep(5)
                else:
                    dest.rename(tmp / "artifact")
                    return run_id
        if result != "waiting":
            raise RuntimeError(f"Database export ended with {result}")
    raise TimeoutError(f"Database export did not complete in time: {url}")


def verify_snapshot(tmp: Path) -> Path:
    # Only open the compressed data after OpenSSL verifies the authentication tag.
    archive = tmp / "papers.gz"
    run("openssl", "cms", "-decrypt", "-binary", "-inform", "DER",
        "-in", tmp / "artifact" / "papers.cms", "-recip", tmp / "recipient.pem",
        "-inkey", tmp / "key.pem", "-out", archive, stderr=subprocess.PIPE)
    snapshot = tmp / "papers.db"
    with gzip.open(archive, "rb") as src, snapshot.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    with sqlite3.connect(snapshot.resolve().as_uri() + "?mode=ro", uri=True) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Invalid SQLite database")
        count = db.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        if not count:
            raise ValueError("Empty paper database")
    print(f"Verified {count} papers")
    return snapshot


def main():
    os.umask(0o077)
    folder = Path(".local/cloud-db")
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        tmp = Path(temp)
        run_id = download(tmp, make_recipient(tmp))
        snapshot = verify_snapshot(tmp)
        output = folder / f"papers-{run_id}.db"
        digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()
        # A hard link inside this directory creates the backup atomically without overwriting.
        os.link(snapshot, output)
        output.with_suffix(".db.sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii")
        print(output.resolve())


if __name__ == "__main__":
    main()
