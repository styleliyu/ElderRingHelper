"""Exercise release snapshots in a bounded, isolated Docker Compose project.

Python 3.6+, existing local Python image only; no ports, production mounts or
network. Leaves a JSON report and removes only this run's containers/tags.
"""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time
import uuid

import deployment_state as state


PROBE = '''import json, os, sqlite3, sys, time
from pathlib import Path
if len(sys.argv) == 1:
    while True: time.sleep(30)
expected = os.environ["EXPECTED_RELEASE"]
assert Path("/app/config/rag/version").read_text() == expected
for name in ("rag", "detail-v2"):
    root = Path("/app/artifacts") / name
    data = json.loads((root / "current-manifest.json").read_text())
    assert data["active_build_id"] == expected
    with sqlite3.connect("file:" + str(root / data["database_path"]) + "?mode=ro", uri=True) as db:
        assert db.execute("select version from release").fetchone()[0] == expected
print(expected)
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--base-image", default="elden-rag:public-demo")
    args = parser.parse_args()
    root = args.root.resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    project = "r2-check-" + uuid.uuid4().hex[:12]
    compose_path = root / "compose.json"
    snapshots = root / "snapshots"
    report = {"project": project, "status": "running", "checks": []}
    config = root / "config"
    config.mkdir(mode=0o755)
    (root / "probe.py").write_text(PROBE)
    for name in ("rag", "detail-v2"):
        directory = root / name
        directory.mkdir(mode=0o755)
        for version in ("a", "b"):
            with sqlite3.connect(str(directory / (version + ".sqlite3"))) as db:
                db.execute("create table release(version text)")
                db.execute("insert into release values (?)", (version,))
    def select(version):
        (config / "version").write_text(version)
        for name in ("rag", "detail-v2"):
            directory = root / name
            database = directory / (version + ".sqlite3")
            (directory / "current-manifest.json").write_text(json.dumps({
                "active_build_id": version, "database_path": database.name,
                "database_sha256": state.digest(database),
            }))
    def compose(version, expected=None):
        value = {"name": project, "services": {"elden-rag": {
            "image": project + ":" + version, "network_mode": "none",
            "user": "1000:1000",
            "mem_limit": "48m", "cpus": 0.15, "pids_limit": 32,
            "read_only": True, "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "environment": {"EXPECTED_RELEASE": expected or version},
            "command": ["python", "/probe.py"],
            "healthcheck": {"test": ["CMD", "python", "/probe.py", "--check"],
                            "interval": "1s", "timeout": "3s", "retries": 2},
            "volumes": [
                {"type": "bind", "source": str(config), "target": "/app/config/rag", "read_only": True},
                *[{"type": "bind", "source": str(root / name), "target": "/app/artifacts/" + name, "read_only": True}
                  for name in ("rag", "detail-v2")],
            ],
        }}}
        compose_path.write_text(json.dumps(value))
    def docker_compose(*commands):
        return state.command("docker", "compose", "-p", project, "-f", str(compose_path), *commands)
    def wait_health(expected):
        for _ in range(30):
            cid = docker_compose("ps", "-q", "elden-rag")
            if cid:
                info = json.loads(state.command("docker", "inspect", cid))[0]
                if info["State"].get("Health", {}).get("Status") == expected:
                    return cid
            time.sleep(1)
        raise RuntimeError("Fixture did not become " + expected)
    os.chdir(str(root))
    os.environ["COMPOSE_FILE"] = str(compose_path)
    os.environ["COMPOSE_PROJECT_NAME"] = project
    try:
        state.command("docker", "image", "inspect", args.base_image)
        for version in ("a", "b"):
            (root / "Dockerfile").write_text("FROM " + args.base_image + "\nLABEL org.opencontainers.image.revision=" + version + "\nCOPY probe.py /probe.py\n")
            state.command("docker", "build", "--network=none", "--pull=false", "-t", project + ":" + version, str(root))
        select("a")
        compose("a")
        docker_compose("up", "-d", "--no-build")
        wait_health("healthy")
        previous = state.capture(snapshots, project)
        report["checks"].append("capture healthy A")
        select("b")
        compose("b")
        docker_compose("up", "-d", "--no-build")
        wait_health("healthy")
        state.accept(snapshots, previous, "b", project)
        report["checks"].append("accept B image/config/SQLite")
        rollback_before = (snapshots / "rollback-release.json").read_bytes()
        same = state.capture(snapshots, project)
        state.accept(snapshots, same, "b", project)
        assert (snapshots / "rollback-release.json").read_bytes() == rollback_before
        report["checks"].append("repeat B retains A rollback")
        compose("b", "invalid")
        docker_compose("up", "-d", "--no-build")
        wait_health("unhealthy")
        state.restore(previous)
        cid = wait_health("healthy")
        assert state.command("docker", "exec", cid, "python", "/probe.py", "--check") == "a"
        assert (config / "version").read_text() == "b"
        report["checks"].append("failed candidate restores A with frozen config/pointers; host B unchanged")
        restored = state.capture(snapshots, project)
        state.validate_snapshot(restored)
        assert json.loads((restored / "release.json").read_text())["revision"] == "a"
        report["checks"].append("recapture restored container and validate database hashes")
        report["status"] = "passed"
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = str(exc)
        raise
    finally:
        state.write_json(root / "report.json", report)
        if compose_path.exists():
            docker_compose("down", "--remove-orphans")
        tags = state.command("docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}}").splitlines()
        for tag in tags:
            if tag.startswith(project + ":"):
                state.command("docker", "image", "rm", tag)
        print(json.dumps(report))


if __name__ == "__main__":
    main()
