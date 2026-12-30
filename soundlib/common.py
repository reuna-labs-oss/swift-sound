"""Pinned tools, process running, scratch directories, and the parallel task runner."""

import concurrent.futures as cf
import contextlib
import fcntl
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = tomllib.loads((ROOT / "toolchain.lock").read_text())
LINUX = sys.platform == "linux"
HOST_ARCH = "x86_64" if LINUX else "arm64"
if LINUX:
    for tool in ("swift", "saw"):
        LOCK[tool].update(LOCK["linux"][tool])
    LOCK["targets"]["standard"] = LOCK["linux"]["standard"]
_local = ROOT / "toolchain.local.toml"
_LOCAL = tomllib.loads(_local.read_text()) if _local.exists() else {}
SWIFT_BIN, SAW_BIN = (
    Path(os.path.expanduser(os.environ.get(f"SOUND_{t.upper()}_BIN") or _LOCAL.get(t) or LOCK[t]["bin"])) for t in ("swift", "saw")
)
JOBS = int(os.environ.get("SOUND_JOBS", max(1, (os.cpu_count() or 4) // 2)))
# The same limit for the whole machine: every run of sound shares it, however many are started.
SLOTS = max(1, (os.cpu_count() or 4) // 2)
SLOT_DIR = Path("~/.cache/swift-sound/slots").expanduser()
TIMEOUT = int(os.environ.get("SOUND_TIMEOUT", "120"))
MEMORY = int(os.environ.get("SOUND_MEMORY", "4096"))  # MiB, for one tool and the solvers it starts
SOLVER = os.environ.get("SOUND_SOLVER", "bitwuzla")  # a contract or a unit can name another
BUILD = Path(os.environ.get("SOUND_BUILD", ".sound")).resolve()


class Fail(Exception):
    pass


class Skip(Exception):
    """Not checked, and said so. Never counted as a pass."""


@contextlib.contextmanager
def slot():
    """One of the machine's slots. The lock is the kernel's, so it is freed however a run ends."""
    SLOT_DIR.mkdir(parents=True, exist_ok=True)
    while True:
        for i in range(SLOTS):
            with open(SLOT_DIR / str(i), "w") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                yield
                return
        time.sleep(0.05)


_live = set()  # process groups


def stop(pgid):
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pgid, signal.SIGKILL)


def stop_all(*_):
    for g in list(_live):
        stop(g)
    os._exit(130)


def memory(pgid):
    out = subprocess.run(["ps", "-axo", "pgid=,rss="], capture_output=True, text=True, check=False).stdout
    return sum(int(r) for g, r in (l.split() for l in out.splitlines()) if int(g) == pgid) // 1024


def run(cmd, timeout=TIMEOUT, **kw):
    """Each tool gets a process group of its own. saw starts solvers and leaves them running when it is
    killed, so the group is ended as a whole: at the end, at a limit, and when sound is interrupted."""
    name = Path(str(cmd[0])).name
    with slot():
        p = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True, **kw)
        _live.add(p.pid)
        try:
            end = time.time() + timeout
            while True:
                try:
                    out, err = p.communicate(timeout=min(5, max(0.01, end - time.time())))
                    return p.returncode, out + err
                except subprocess.TimeoutExpired:
                    if time.time() >= end:
                        raise Fail(
                            f"timeout after {timeout}s: {name}"
                            + (" (does every loop, and every length, have a bound that follows from the code?)" if name == "saw" else "")
                        ) from None
                    if (m := memory(p.pid)) > MEMORY:
                        raise Fail(f"{name} used {m} MiB, over the limit of {MEMORY} (SOUND_MEMORY)") from None
        finally:
            stop(p.pid)
            p.wait()
            _live.discard(p.pid)


def workdir(*parts):
    d = BUILD.joinpath(*parts)
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    return d


def cryptol_env(home, path):
    return dict(os.environ, PATH=f"{SAW_BIN}:/usr/bin:/bin", HOME=str(home), CRYPTOLPATH=":".join(map(str, path)))


class Once:
    """A value computed by the first task that needs it. A failure is remembered too."""

    def __init__(self, fn):
        self.fn, self.lock, self.v, self.e = fn, threading.Lock(), None, None

    def get(self):
        with self.lock:
            if self.v is None and self.e is None:
                try:
                    self.v = self.fn()
                except (Fail, Skip) as e:
                    self.e = e
        if self.e:
            raise self.e
        return self.v


def execute(tasks, verbose=False):
    """-> results, ok. Prints failures and skips in full and passes as one line per group."""
    res, t0, groups, seen = {}, time.time(), {}, {}

    def one(t):
        s = time.time()
        try:
            r = ("PASS", t[1]())
        except Skip as e:
            r = ("SKIP", str(e))
        except Fail as e:
            r = ("FAIL", str(e))
        except Exception as e:  # a bug in sound is a failure, never a pass
            r = ("FAIL", f"internal: {type(e).__name__}: {e}")
        return t[0], *r, time.time() - s

    with cf.ThreadPoolExecutor(JOBS) as ex:
        for name, st, msg, dt in ex.map(one, tasks):
            res[name] = {"status": st, "detail": msg, "seconds": round(dt, 1)}
            g = groups.setdefault(name.split("/")[0], {"PASS": 0, "SKIP": 0, "FAIL": 0})
            g[st] += 1
            if st == "FAIL":  # one cause can fail many checks: show it once
                seen[msg] = seen.get(msg, 0) + 1
                if seen[msg] > 1 and not verbose:
                    continue
            if st == "SKIP" and not verbose:
                continue
            if verbose or st != "PASS":
                print(f"{st} {name} [{dt:.1f}s] " + (msg if st != "FAIL" else "\n    " + msg.strip().replace("\n", "\n    ")), flush=True)
    if more := sum(n - 1 for n in seen.values()) if not verbose else 0:
        print(f"... and {more} more failures with a cause already shown (-v lists them)")
    for why in sorted({r["detail"] for r in res.values() if r["status"] == "SKIP"}):
        print(f"SKIP {sum(r['detail'] == why for r in res.values())} checks: {why}")
    print()
    for g, n in groups.items():
        print(
            f"{'FAIL' if n['FAIL'] else 'PASS' if n['PASS'] else 'SKIP'}  {g:9} {n['PASS']} passed"
            + "".join(f", {n[k]} {w}" for k, w in (("FAIL", "FAILED"), ("SKIP", "not checked")) if n[k])
        )
    failed = sum(n["FAIL"] for n in groups.values())
    print(f"{len(res)} checks in {time.time() - t0:.0f}s, {failed} failed")
    return res, not failed and any(n["PASS"] for n in groups.values())


def doctor():
    ok = True
    for name, cmd, want in (
        ("swift", [SWIFT_BIN / "swiftc", "--version"], LOCK["swift"]["version"]),
        ("saw", [SAW_BIN / "saw", "--version"], LOCK["saw"]["version"]),
    ):
        try:
            got = run(cmd)[1].strip().splitlines() or ["no output"]
        except FileNotFoundError:
            got = ["missing: " + str(cmd[0])]
        hit = any(want in l for l in got)
        ok &= hit
        if not hit:
            print(
                f"FAIL {name}: {got[0]} (want {want})"
                + ("; run tools/fetch-saw.sh" if name == "saw" else "; set SOUND_SWIFT_BIN or toolchain.local.toml")
            )
    return ok
