"""Back up a running WearFlow Compose project, or restore to fresh volumes."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time


def compose(*args, **kwargs):
    return subprocess.run(["docker", "compose", *args], check=True, **kwargs)


def sql(query):
    return compose("exec", "-T", "db", "psql", "-U", "wearflow", "-d", "wearflow",
                   "-Atc", query, capture_output=True, text=True).stdout.strip()


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def backup(target):
    target.mkdir(parents=True, exist_ok=False)
    compose("stop", "web")
    try:
        deadline = time.monotonic() + 600
        while int(sql("SELECT (SELECT count(*) FROM uploads WHERE status IN ('queued','processing')) + "
                      "(SELECT count(*) FROM tryons WHERE status IN ('queued','processing'))")):
            if time.monotonic() >= deadline:
                raise SystemExit("Pending jobs did not drain in ten minutes. Backup aborted.")
            time.sleep(2)
        compose("stop", "worker")
        compose("run", "--rm", "-T", "--no-deps", "web", "python", "-m", "scripts.objects", "verify")
        with (target / "database.dump").open("wb") as out:
            compose("exec", "-T", "db", "pg_dump", "-Fc", "-U", "wearflow", "wearflow", stdout=out)
        with (target / "images.tar.gz").open("wb") as out:
            compose("run", "--rm", "-T", "--no-deps", "web", "python", "-m", "scripts.objects", "export", stdout=out)
        files = ["database.dump", "images.tar.gz"]
        (target / "checksums.json").write_text(json.dumps({f: digest(target / f) for f in files}))
    finally:
        compose("start", "worker", "web")


def restore(source):
    manifest = json.loads((source / "checksums.json").read_text())
    for name in ("database.dump", "images.tar.gz"):
        if digest(source / name) != manifest[name]:
            raise SystemExit(f"Backup checksum failed: {name}")
    active = compose("ps", "--services", "--status", "running", capture_output=True, text=True).stdout.split()
    if "worker" in active or "web" in active:
        raise SystemExit("Restore into a fresh project with only db and storage running.")
    if sql("SELECT count(*) FROM pg_tables WHERE schemaname='public'") != "0":
        raise SystemExit("Restore requires an empty destination database.")
    with (source / "images.tar.gz").open("rb") as src:
        compose("run", "--rm", "-T", "--no-deps", "web", "python", "-m", "scripts.objects", "restore", stdin=src)
    with (source / "database.dump").open("rb") as src:
        compose("exec", "-T", "db", "pg_restore", "--single-transaction", "--no-owner",
                "-U", "wearflow", "-d", "wearflow", stdin=src)
    compose("run", "--rm", "-T", "--no-deps", "web", "python", "-m", "scripts.objects", "verify")
    compose("up", "-d", "web", "worker")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    (backup if args.action == "backup" else restore)(args.directory)
