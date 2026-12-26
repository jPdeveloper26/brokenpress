"""Where a broken site lives: a local WordPress install or a Docker container.

Both backends expose the same small surface: run WP-CLI, run harness PHP, reset to a
clean snapshot, fetch a page, and read files. Harness PHP is piped through
`wp eval-file -` so nothing has to be copied into the site.
"""

from __future__ import annotations

import http.client
import json
import os
import shlex
import shutil
import socket
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

HARNESS_STATE = "/tmp/brokenpress-state.json"
OUTPUT_LIMIT = 4000


@dataclass
class CommandResult:
    code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.code == 0

    def text(self, limit: int = OUTPUT_LIMIT) -> str:
        out = (self.stdout + ("\n" + self.stderr if self.stderr.strip() else "")).strip()
        return out if len(out) <= limit else out[:limit] + f"\n[... {len(out) - limit} more characters]"


@dataclass
class Page:
    status: int
    location: str
    body: str


def _clean_stderr(stderr: str) -> str:
    """Drop PHP deprecation noise that local PHP versions add to every WP-CLI call."""
    lines = [ln for ln in stderr.splitlines() if "Deprecated:" not in ln and ln.strip()]
    return "\n".join(lines)


class Site:
    root: str

    def wp(self, args: list[str], skip_plugins: bool = False, stdin: str | None = None,
           timeout: int = 120) -> CommandResult:
        raise NotImplementedError

    def run_php(self, code: str, skip_plugins: bool = True) -> CommandResult:
        """Run harness PHP inside WordPress (never exposed to the agent)."""
        args = ["eval-file", "-"]
        if skip_plugins:
            args += ["--skip-plugins", "--skip-themes"]
        return self.wp(args, stdin=code)

    def reset(self) -> None:
        raise NotImplementedError

    def fetch(self, path: str, host: str) -> Page:
        raise NotImplementedError

    def read_file(self, rel: str) -> CommandResult:
        raise NotImplementedError

    def list_dir(self, rel: str) -> CommandResult:
        raise NotImplementedError

    def close(self) -> None:
        pass


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class LocalSite(Site):
    """A WordPress install on this machine (Linux or macOS), reset from a file snapshot."""

    def __init__(self, root: str = "/var/www/html", snapshot: str = "/tmp/brokenpress-clean",
                 wp_bin: str = "wp") -> None:
        self.root = root
        self.snapshot = Path(snapshot)
        self.wp_bin = wp_bin
        self._server: subprocess.Popen[bytes] | None = None
        self._port = 0

    @property
    def content(self) -> Path:
        return Path(self.root) / "wp-content"

    def wp(self, args: list[str], skip_plugins: bool = False, stdin: str | None = None,
           timeout: int = 120) -> CommandResult:
        cmd = [self.wp_bin, f"--path={self.root}", *args]
        if skip_plugins and "--skip-plugins" not in args:
            cmd.append("--skip-plugins")
        env = {**os.environ, "WP_CLI_ALLOW_ROOT": "1"}
        try:
            proc = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout,
                                  env=env, cwd=self.root)
        except subprocess.TimeoutExpired:
            return CommandResult(124, "", f"timed out after {timeout}s")
        return CommandResult(proc.returncode, proc.stdout, _clean_stderr(proc.stderr))

    def make_snapshot(self) -> None:
        """Record the current (clean) site so reset() can return to it."""
        if self.snapshot.exists():
            shutil.rmtree(self.snapshot)
        self.snapshot.mkdir(parents=True)
        shutil.copytree(self.content / "database", self.snapshot / "database")
        shutil.copytree(self.content / "plugins", self.snapshot / "plugins", symlinks=True)

    def reset(self) -> None:
        if not (self.snapshot / "database").exists():
            raise RuntimeError(f"No snapshot at {self.snapshot}; run `brokenpress snapshot` on a clean site.")
        for name in ("database", "plugins"):
            shutil.rmtree(self.content / name, ignore_errors=True)
            shutil.copytree(self.snapshot / name, self.content / name, symlinks=True)
        shutil.rmtree(self.content / "mu-plugins", ignore_errors=True)
        for leftover in (Path(self.root) / ".maintenance", self.content / "debug.log"):
            leftover.unlink(missing_ok=True)
        Path(HARNESS_STATE).unlink(missing_ok=True)

    def _ensure_server(self) -> None:
        if self._server and self._server.poll() is None:
            return
        # Opcache off: resets rewrite plugin files faster than its timestamp check notices.
        self._port = _free_port()
        self._server = subprocess.Popen(
            ["php", "-d", "opcache.enable=0", "-S", f"127.0.0.1:{self._port}", "-t", self.root],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self._port), timeout=0.2).close()
                return
            except OSError:
                time.sleep(0.1)

    def fetch(self, path: str, host: str) -> Page:
        self._ensure_server()
        conn = http.client.HTTPConnection("127.0.0.1", self._port, timeout=30)
        try:
            conn.request("GET", path, headers={"Host": host})
            resp = conn.getresponse()
            body = resp.read(200_000).decode("utf-8", "replace")
            return Page(resp.status, resp.getheader("Location") or "", body)
        except OSError as exc:
            return Page(0, "", f"request failed: {exc}")
        finally:
            conn.close()

    def _inside(self, rel: str) -> Path:
        target = (Path(self.root) / rel).resolve()
        if Path(self.root).resolve() not in (target, *target.parents):
            raise ValueError("path escapes the site root")
        return target

    def read_file(self, rel: str) -> CommandResult:
        target = self._inside(rel)
        if not target.is_file():
            return CommandResult(1, "", f"No such file: {rel}")
        return CommandResult(0, target.read_text("utf-8", "replace"), "")

    def list_dir(self, rel: str) -> CommandResult:
        target = self._inside(rel or ".")
        if not target.is_dir():
            return CommandResult(1, "", f"No such directory: {rel}")
        names = sorted(p.name + ("/" if p.is_dir() else "") for p in target.iterdir())
        return CommandResult(0, "\n".join(names), "")

    def close(self) -> None:
        if self._server and self._server.poll() is None:
            self._server.terminate()
            self._server.wait(timeout=5)


_FETCH_PHP = r"""
$ctx = stream_context_create(['http' => ['method' => 'GET', 'header' => 'Host: ' . getenv('BP_HOST') . "\r\n",
  'follow_location' => 0, 'ignore_errors' => true, 'timeout' => 30]]);
$body = @file_get_contents('http://127.0.0.1:8080' . getenv('BP_PATH'), false, $ctx);
echo json_encode(['headers' => $http_response_header ?? [], 'body' => substr((string) $body, 0, 200000)]);
"""


class DockerSite(Site):
    """A disposable container from WP-Bench's runtime image (WordPress 7.1 on SQLite)."""

    def __init__(self, image: str = "wp-bench-grader:dev", docker: str = "docker") -> None:
        self.root = "/var/www/html"
        self.image = image
        self.docker = docker
        self.name = f"brokenpress-{uuid.uuid4().hex[:8]}"
        self._started = False

    def _docker(self, args: list[str], stdin: str | None = None, timeout: int = 120) -> CommandResult:
        try:
            proc = subprocess.run([self.docker, *args], input=stdin, capture_output=True, text=True,
                                  timeout=timeout)
        except subprocess.TimeoutExpired:
            return CommandResult(124, "", f"timed out after {timeout}s")
        return CommandResult(proc.returncode, proc.stdout, _clean_stderr(proc.stderr))

    def _sh(self, script: str, timeout: int = 120) -> CommandResult:
        return self._docker(["exec", self.name, "sh", "-c", script], timeout=timeout)

    def start(self) -> None:
        if self._started:
            return
        run = self._docker(["run", "-d", "--init", "--rm", "--name", self.name, self.image])
        if not run.ok:
            raise RuntimeError(f"docker run failed: {run.text()}")
        for _ in range(240):
            if self._sh("test -f /tmp/wp-bench-ready").ok:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("WordPress container did not become ready in 120s")
        snap = self._sh("rm -rf /tmp/bp-clean && mkdir -p /tmp/bp-clean && "
                        "cp -a wp-content/database wp-content/plugins /tmp/bp-clean/")
        if not snap.ok:
            raise RuntimeError(f"could not snapshot the container: {snap.text()}")
        self._docker(["exec", "-d", self.name, "php", "-d", "opcache.enable=0",
                      "-S", "127.0.0.1:8080", "-t", self.root])
        self._started = True

    def wp(self, args: list[str], skip_plugins: bool = False, stdin: str | None = None,
           timeout: int = 120) -> CommandResult:
        self.start()
        cmd = ["exec", "-i", "-w", self.root, self.name, "wp", "--allow-root", f"--path={self.root}", *args]
        if skip_plugins and "--skip-plugins" not in args:
            cmd.append("--skip-plugins")
        return self._docker(cmd, stdin=stdin, timeout=timeout)

    def _alive(self) -> bool:
        res = self._docker(["inspect", "-f", "{{.State.Running}}", self.name], timeout=30)
        return res.ok and res.stdout.strip() == "true"

    def reset(self) -> None:
        # Docker Desktop restarts or sleep can remove the container between episodes (it runs
        # with --rm). Start a fresh one instead of failing the whole run.
        if self._started and not self._alive():
            self._started = False
            self.name = f"brokenpress-{uuid.uuid4().hex[:8]}"
        self.start()
        res = self._sh(
            "cd /var/www/html && rm -rf wp-content/database wp-content/plugins wp-content/mu-plugins "
            ".maintenance wp-content/debug.log " + HARNESS_STATE + " && "
            "cp -a /tmp/bp-clean/database /tmp/bp-clean/plugins wp-content/"
        )
        if not res.ok:
            raise RuntimeError(f"reset failed: {res.text()}")

    def fetch(self, path: str, host: str) -> Page:
        self.start()
        res = self._docker(["exec", "-e", f"BP_HOST={host}", "-e", f"BP_PATH={path}", self.name,
                            "php", "-r", _FETCH_PHP])
        try:
            data = json.loads(res.stdout)
        except json.JSONDecodeError:
            return Page(0, "", f"request failed: {res.text()}")
        headers: list[str] = data.get("headers") or []
        status = int(headers[0].split()[1]) if headers and len(headers[0].split()) > 1 else 0
        location = next((h.split(":", 1)[1].strip() for h in headers if h.lower().startswith("location:")), "")
        return Page(status, location, data.get("body", ""))

    def read_file(self, rel: str) -> CommandResult:
        return self._sh(f"cd {self.root} && cat -- {shlex.quote(rel)}")

    def list_dir(self, rel: str) -> CommandResult:
        return self._sh(f"cd {self.root} && ls -1p -- {shlex.quote(rel or '.')}")

    def close(self) -> None:
        if self._started:
            self._docker(["rm", "-f", self.name])
            self._started = False
