# Chạy: python -m unittest discover test
import importlib.util, json, shutil, subprocess, tempfile, unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "scripts" / "deploy-agent.py"


def sh(cwd, *cmd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True)


class DeployAgent(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        infra = self.tmp / "Procurement-Infra"
        (infra / "scripts").mkdir(parents=True)
        shutil.copy(SRC, infra / "scripts")
        for name in ("Procurement-Backend", "Procurement-Frontend"):
            origin, clone = self.tmp / f"origin-{name}", self.tmp / name
            (origin / "migrations").mkdir(parents=True)
            sh(origin, "git", "init", "-q")
            for n, tag in enumerate(["v0.1.0-rc.1", "v0.1.0-rc.2", "v0.1.0"], 1):
                (origin / "migrations" / f"00{n}.sql").write_text("select 1;")
                sh(origin, "git", "add", "-A")
                sh(origin, "git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", f"change {n}")
                sh(origin, "git", "tag", tag)
            sh(self.tmp, "git", "clone", "-q", str(origin), str(clone))
        self.infra, self.calls, self.fail = infra, [], None

    def agent(self, env="dev", request=None):
        (self.infra / ".env").write_text(f"DEPLOY_ENV={env}\n") if not (self.infra / ".env").exists() else None
        spec = importlib.util.spec_from_file_location("agent", self.infra / "scripts" / "deploy-agent.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        real = mod.run

        def fake(cmd, log, **kw):
            if cmd[0] == "git":
                return real(cmd, log, **kw)
            self.calls.append((" ".join(cmd), (kw.get("env") or {}).get("APP_VERSION")))
            if self.fail and self.fail(*self.calls[-1]):
                raise RuntimeError("boom")
            return ""

        mod.run = fake
        state_dir = self.infra / "deploy-state"
        state_dir.mkdir(exist_ok=True)
        if request:
            (state_dir / "request.json").write_text(json.dumps(request))
        mod.main()
        self.assertFalse((state_dir / "request.json").exists())
        return json.loads((state_dir / "state.json").read_text(encoding="utf-8"))

    def test_releases_and_deploy(self):
        state = self.agent(request={"action": "deploy", "version": "v0.1.0-rc.2", "requestedBy": "sysadmin"})
        self.assertEqual([r["version"] for r in state["releases"]], ["v0.1.0", "v0.1.0-rc.2", "v0.1.0-rc.1"])
        self.assertEqual(state["releases"][1]["migrations"], ["002.sql"])
        self.assertEqual((state["current"], state["history"][0]["status"]), ("v0.1.0-rc.2", "DEPLOYED"))
        self.assertIn("APP_VERSION=v0.1.0-rc.2", (self.infra / ".env").read_text())
        self.assertTrue((self.tmp / "build-backend" / "migrations" / "002.sql").exists())
        order = [c for c, _ in self.calls]
        self.assertLess(order.index("bash scripts/backup-db.sh"), next(i for i, c in enumerate(order) if "migrate.js" in c))

    def test_rejects_unknown_and_rc_on_prod(self):
        state = self.agent(env="prod", request={"action": "deploy", "version": "v0.1.0-rc.2"})
        self.assertEqual([r["version"] for r in state["releases"]], ["v0.1.0"])
        self.assertIsNone(state["current"])
        self.assertEqual(self.calls, [])
        state = self.agent(request={"action": "deploy", "version": "main; rm -rf /"})
        self.assertEqual(self.calls, [])
        self.assertTrue(state["error"])

    def test_health_failure_rolls_back(self):
        self.agent(request={"action": "deploy", "version": "v0.1.0-rc.1"})
        self.fail = lambda cmd, version: " node -e " in cmd and version == "v0.1.0"
        state = self.agent(request={"action": "deploy", "version": "v0.1.0"})
        self.assertEqual((state["current"], state["history"][0]["status"]), ("v0.1.0-rc.1", "ROLLED_BACK"))
        self.assertIn("APP_VERSION=v0.1.0-rc.1", (self.infra / ".env").read_text())

    def test_auto_dev_only_no_retry(self):
        self.fail = lambda cmd, version: " build " in cmd
        state = self.agent(request={"action": "auto", "enabled": True})
        self.assertEqual(state["history"][0]["trigger"], "auto")
        self.assertEqual(len(self.agent()["history"]), 1)


if __name__ == "__main__":
    unittest.main()
