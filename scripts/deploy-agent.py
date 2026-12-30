#!/usr/bin/env python3
"""Trình triển khai chạy trên VM, ngoài container.

App chỉ ghi request.json; file này kiểm tra rồi mới chạy git và docker compose.
Chỉ nhận tag vX.Y.Z-rc.N (Dev) hoặc vX.Y.Z, có ở cả Backend và Frontend. Prod chỉ nhận vX.Y.Z.
"""
import json, os, re, shutil, subprocess, sys, tarfile, tempfile
from datetime import datetime, timezone
from pathlib import Path

INFRA = Path(__file__).resolve().parent.parent
TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+))?$")
SERVICES = ["api", "web-user", "web-admin"]
KEEP = 10
REPOS = {"backend": "Procurement-Backend", "frontend": "Procurement-Frontend"}


def read_env():
    env = {}
    path = INFRA / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


CONF = read_env()
STATE_DIR = (INFRA / CONF.get("DEPLOY_DIR", "deploy-state")).resolve()
ENV_NAME = CONF.get("DEPLOY_ENV", "dev")
COMPOSE = ["docker", "compose", "-f", "docker-compose.yml"] + (["-f", "docker-compose.prod.yml"] if ENV_NAME == "prod" else [])
# Đã bật giám sát thì deploy phải nạp kèm, nếu không api mất PROMETHEUS_URL.
if "docker-compose.monitoring.yml" in CONF.get("COMPOSE_FILE", ""):
    COMPOSE += ["-f", "docker-compose.monitoring.yml"]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def version_key(tag):
    a, b, c, rc = TAG.match(tag).groups()
    return int(a), int(b), int(c), int(rc) if rc else 10**9


def allowed(tag):
    m = TAG.match(tag or "")
    return bool(m) and (ENV_NAME != "prod" or m.group(4) is None)


def run(cmd, log, cwd=INFRA, env=None):
    log.append("$ " + " ".join(cmd))
    p = subprocess.run(cmd, cwd=cwd, env={**os.environ, **(env or {})}, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", timeout=1800)
    log.extend(p.stdout.splitlines()[-40:])
    if p.returncode:
        raise RuntimeError(f"Lệnh thất bại ({p.returncode}): {' '.join(cmd[:4])}")
    return p.stdout


def repo(name):
    return (INFRA / ".." / REPOS[name]).resolve()


def git(name, *args):
    return run(["git", *args], [], cwd=repo(name)).strip()


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(state):
    tmp = STATE_DIR / "state.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE_DIR / "state.json")


def releases():
    """Tối đa 10 phiên bản mới nhất có ở cả hai repo, kèm thay đổi so với bản trước."""
    found = {n: {t for t in git(n, "tag").split() if allowed(t)} for n in REPOS}
    tags = sorted(found["backend"] & found["frontend"], key=version_key, reverse=True)
    out = []
    for i, tag in enumerate(tags[:KEEP]):
        previous = tags[i + 1] if i + 1 < len(tags) else None
        item = {"version": tag, "changes": {}, "migrations": []}
        for n in REPOS:
            span = [f"{previous}..{tag}"] if previous else ["-20", tag]
            item["changes"][n] = git(n, "log", "--format=%h %s", *span).splitlines()[:50]
        item["date"] = git("backend", "log", "-1", "--format=%cI", tag)
        cmd = ["diff", "--name-only", "--diff-filter=A", previous, tag] if previous else ["ls-tree", "-r", "--name-only", tag]
        item["migrations"] = [f.split("/")[-1] for f in git("backend", *cmd, "--", "migrations").splitlines()]
        out.append(item)
    return out


def extract(tag):
    """Giải nén tag ra build-backend, build-frontend (git archive điền số commit vào version.js)."""
    for n in REPOS:
        target = INFRA.parent / f"build-{n}"
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "src.tar"
            run(["git", "archive", "--format=tar", "-o", str(archive), tag], [], cwd=repo(n))
            shutil.rmtree(target, ignore_errors=True)
            with tarfile.open(archive) as tar:
                tar.extractall(target, filter="data")


def compose_env(tag):
    return {"APP_VERSION": tag, "BACKEND_DIR": "../build-backend", "FRONTEND_DIR": "../build-frontend"}


def persist(values):
    path = INFRA / ".env"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    left = dict(values)
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in left:
            lines[i] = f"{key}={left.pop(key)}"
    lines += [f"{k}={v}" for k, v in left.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def healthy(log, env):
    probe = ("const t=Date.now();(async function f(){try{if((await fetch('http://localhost:8080/health')).ok)process.exit(0)}"
             "catch(e){}if(Date.now()-t>90000)process.exit(1);setTimeout(f,3000)})()")
    run(COMPOSE + ["exec", "-T", "api", "node", "-e", probe], log, env=env)


def switch(tag, log):
    env = compose_env(tag)
    run(COMPOSE + ["up", "-d", "--no-deps", *SERVICES], log, env=env)
    healthy(log, env)
    # Nginx giữ địa chỉ container cũ cho tới khi nạp lại.
    run(COMPOSE + ["exec", "-T", "nginx", "nginx", "-s", "reload"], log, env=env)


def deploy(state, tag, who, trigger):
    release = next((r for r in state["releases"] if r["version"] == tag), None)
    if not release:
        raise RuntimeError("Phiên bản không có trong danh sách được phép.")
    previous = state.get("current")
    record = {"version": tag, "previous": previous, "status": "RUNNING", "trigger": trigger, "requestedBy": who,
              "startedAt": now(), "finishedAt": None, "step": "", "error": None, "log": [], **{k: release[k] for k in ("changes", "migrations")}}
    state["history"] = [record, *state["history"]][:KEEP]
    log, switched = record["log"], False

    def step(name):
        record["step"] = name
        log.append(f"== {name}")
        save(state)

    try:
        step("Sao lưu cơ sở dữ liệu")
        run(["bash", "scripts/backup-db.sh"], log)
        step("Lấy mã nguồn")
        extract(tag)
        step("Build image")
        run(COMPOSE + ["build", *SERVICES], log, env=compose_env(tag))
        step("Chạy migration")
        run(COMPOSE + ["run", "--rm", "--no-deps", "api", "node", "src/migrate.js"], log, env=compose_env(tag))
        step("Khởi động và kiểm tra sức khỏe")
        switched = True
        switch(tag, log)
        persist(compose_env(tag))
        state["current"] = tag
        record["status"] = "DEPLOYED"
    except Exception as e:
        record["status"], record["error"] = "DEPLOY_FAILED", f"{record['step']}: {e}"
        if previous:
            try:
                extract(previous)
                if switched:
                    switch(previous, log)
                    record["status"] = "ROLLED_BACK"
            except Exception as again:
                record["error"] += f" | Quay lại {previous} cũng lỗi: {again}"
    record["finishedAt"] = now()
    record["log"] = log[-150:]
    save(state)


def main():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state = {"current": None, "auto": False, "history": [], "releases": [], **load(STATE_DIR / "state.json", {})}
    for h in state["history"]:
        if h["status"] == "RUNNING":
            h.update(status="DEPLOY_FAILED", error="Trình triển khai bị dừng giữa chừng.", finishedAt=now())
    request_file = STATE_DIR / "request.json"
    request = load(request_file, None)
    state.update(env=ENV_NAME, checkedAt=now(), error=None)
    try:
        for n in REPOS:
            run(["git", "fetch", "--tags", "--force", "--quiet", "origin"], [], cwd=repo(n))
        state["releases"] = releases()
    except Exception as e:
        state["error"] = f"Không lấy được phiên bản mới: {e}"

    if ENV_NAME == "prod":
        state["auto"] = False
    elif request and request.get("action") == "auto":
        state["auto"] = request.get("enabled") is True
    save(state)

    try:
        if request and request.get("action") == "deploy":
            deploy(state, request.get("version"), request.get("requestedBy"), "manual")
        elif state["auto"] and state["releases"] and not state["error"]:
            newest = state["releases"][0]["version"]
            newer = not state["current"] or version_key(newest) > version_key(state["current"])
            # Bản đã thử (kể cả lỗi) thì không tự thử lại.
            if newer and all(h["version"] != newest for h in state["history"]):
                deploy(state, newest, None, "auto")
    except Exception as e:
        state["error"] = str(e)
        save(state)
    finally:
        if request is not None:
            request_file.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        import fcntl
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        lock = open(STATE_DIR / "agent.lock", "w")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ImportError:
        pass  # không phải Linux: chỉ dùng khi kiểm thử
    except BlockingIOError:
        sys.exit(0)
    main()
