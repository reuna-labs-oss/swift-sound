"""sound: bounded functional verification of a Swift subset, at the optimized LLVM IR.

    sound check [DIR..]     subset gate, then every contract and lemma
    sound mutants [DIR..]   every recorded mutant must be refuted by a counterexample
    sound corres [DIR..]    the proved IR generates the machine code swiftc emits, and contracts add none
    sound deliver [DIR..]   a client importing the module calls the proved functions, not a copy
    sound all [DIR..]       the four above
    sound replay [DIR..]    KLEE inputs through the real machine code (macOS with Docker)
    sound types DIR         the Cryptol types and signatures a specification can use
    sound init DIR          a new unit, ready to check
    sound selftest          sound's own tests

DIR holds a sound.toml, or directories that do; the default is the current directory. It can also be
one .swift file with native contracts or the LemmaSwift comment subset.
    Sound uses SAW. Run lemmaswift check separately for the Dafny proof.

    --mode embedded|standard|both   compilation mode (default both)
    --arch arm64,x86_64,...         architectures, or all (default x86_64 on Linux, arm64 on macOS)
                                    Embedded also has riscv64, i686, armv7em, armv6m, riscv32, wasm32
    --opt O,Osize                   optimization levels (default both)
    --lemmaswift-extract            require agreement with lemmaswift extract (check and all only)
    --json FILE                     write results with a SHA-256 of every input
    -v                              print every check
"""

import argparse
import hashlib
import json
import os
import signal
import sys
from pathlib import Path

from . import harness, tasks
from .common import BUILD, HOST_ARCH, LINUX, LOCK, ROOT, Fail, doctor, execute, stop_all
from .swift import ARCHS, Cfg
from .unit import Unit

INIT = {
    "sound.toml": """[unit]
sources = ["core.swift"]
spec = "Spec.cry"

[[contract]]
function = "clamp"      # a top-level Swift function
spec = "clamp"          # the Cryptol function its result must equal, for every input

[[mutant]]              # a change the contract has to notice
name = "limit-ignored"
kills = "clamp"
find = "value > limit"
replace = "value > 255"
""",
    "core.swift": """public enum Clamped { case unchanged(UInt32), limited(to: UInt32) }

@export(interface)
public func clamp(_ value: UInt32, limit: UInt32) -> Clamped {
    if value > limit { return .limited(to: limit) }
    return .unchanged(value)
}
""",
    "Spec.cry": """module Spec where
import Types   // generated from the Swift declarations; `sound types` prints it

clamp : [32] -> [32] -> Clamped
clamp value limit = if value <= limit then Clamped_unchanged value else Clamped_limited limit
""",
}


def find(paths, extract=False):
    ds = []
    for p in paths or ["."]:
        p = Path(p)
        if not p.is_dir() and not (p.suffix == ".swift" and p.is_file()):
            raise Fail(f"no directory {p}")
        found = (
            [p]
            if p.suffix == ".swift" or (p / "sound.toml").exists()
            else sorted(q.parent for q in p.glob("**/sound.toml") if not q.resolve().is_relative_to(BUILD))
        )
        if not found:
            raise Fail(f"no sound.toml in or under {p} (sound init DIR makes one)")
        ds += found
    us = [Unit(d, extract=extract) for d in dict.fromkeys(d.resolve() for d in ds)]
    if len({u.name for u in us}) != len(us):
        raise Fail("two units have the same directory name")
    return us


def pick(value, allowed, what):
    xs = value if isinstance(value, list) else [x for x in value.split(",") if x]
    if not xs or set(xs) - set(allowed):
        raise Fail(f"{what}: choose from {', '.join(allowed)}")
    return [x for x in allowed if x in xs]


def main():
    p = argparse.ArgumentParser(prog="sound", usage=__doc__, add_help=False)
    p.add_argument("command", nargs="?", default="help")
    p.add_argument("dirs", nargs="*")
    p.add_argument("--mode", default="both")
    p.add_argument("--arch", default=HOST_ARCH)
    p.add_argument("--opt", default="O,Osize")
    p.add_argument("--json")
    p.add_argument("-v", action="store_true")
    p.add_argument("-h", "--help", action="store_true")
    p.add_argument("--lemmaswift-extract", action="store_true")
    a = p.parse_args()
    if a.lemmaswift_extract and a.command not in ("check", "all"):
        raise Fail("--lemmaswift-extract requires check or all")
    if a.help or a.command == "help":
        print(__doc__)
        return 0
    if a.command == "init":
        if len(a.dirs) != 1:
            raise Fail("sound init DIR")
        d = Path(a.dirs[0])
        d.mkdir(parents=True, exist_ok=True)
        if have := [f for f in INIT if (d / f).exists()]:
            raise Fail(f"{d} already has {', '.join(have)}")
        for f, t in INIT.items():
            (d / f).write_text(t)
        print(f"made {d}; now: sound all {d}")
        return 0
    known = ("check", "mutants", "corres", "deliver", "all", "replay", "types", "selftest")
    if a.command not in known:
        raise Fail(f"unknown command {a.command}; choose from init, {', '.join(known)}")
    modes = ["embedded", "standard"] if a.mode == "both" else pick(a.mode, ["embedded", "standard"], "--mode")
    sel = (modes, pick(ARCHS if a.arch == "all" else a.arch, ARCHS, "--arch"), pick(a.opt, ["O", "Osize"], "--opt"))
    if a.command == "replay" and LINUX:
        raise Fail("replay needs an Apple silicon Mac with Docker; use check or all on Linux")
    if not doctor():
        return 2
    us = [] if a.command == "selftest" else find(a.dirs, a.lemmaswift_extract)
    if a.command == "types":
        for u in us:
            m = next((m for m in modes if m in u.modes), u.modes[0])
            if u.dbc:
                raise Fail(f"{u.name} has its contracts in Swift, so it has no Cryptol types")
            _, hs, d = u.prep(Cfg(m, sel[1][0], "Osize"))
            print((d / "Types.cry").read_text())
            for h in hs:
                print(f"// {h.fn.name}\n//   spec : {harness.spec_signature(h.fn)}")
        return 0
    if a.command == "replay":
        from . import replay

        T = replay.tasks(us, sel)
    elif a.command == "selftest":
        T = tasks.selftest()
    else:
        parts = {
            "check": [tasks.gate, tasks.prove],
            "mutants": [tasks.mutants],
            "corres": [tasks.corres, tasks.erased],
            "deliver": [tasks.deliver],
            "all": [tasks.gate, tasks.prove, tasks.mutants, tasks.corres, tasks.erased, tasks.deliver],
        }[a.command]
        T = [t for f in parts for t in f(us, sel)]
    if not T:
        raise Fail("nothing to check with this selection")
    T += tasks.unselected(us, sel)
    print(
        f"modes: {', '.join(sel[0])}; architectures: {', '.join(sel[1])}; levels: {', '.join(sel[2])}" if us else "sound's own tests",
        flush=True,
    )
    res, ok = execute(T, a.v)
    for u in us:
        for path, record in u.extracted.items():
            if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
                raise Fail(f"{path}: source changed after LemmaSwift extraction")
    if a.json:
        files = (
            {
                f
                for u in us
                for f in [
                    u.dir / "sound.toml",
                    u.spec,
                    ROOT / "library/Sound.swift",
                    *u.srcs,
                    *u.proofs,
                    *u.models,
                    *(f for p in u.path for f in p.glob("*.cry")),
                ]
                if f and f.is_file()
            }
            | {f for f in (ROOT / "soundlib").iterdir() if f.is_file()}
            | {ROOT / "toolchain.lock"}
        )
        out = Path(a.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                {
                    "command": a.command,
                    "ok": ok,
                    "modes": sel[0],
                    "arch": sel[1],
                    "host": sys.platform,
                    "lemmaswift_extraction": {os.path.relpath(p, ROOT): r for u in us for p, r in u.extracted.items()},
                    "lemmaswift_exports": {u.name: u.exports for u in us if u.exports},
                    "targets": LOCK["targets"],
                    "opt": sel[2],
                    "tools": {k: LOCK[k]["version"] for k in ("swift", "saw", "klee")},
                    "inputs": {os.path.relpath(f, ROOT): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(files)},
                    "results": res,
                },
                indent=1,
            )
            + "\n"
        )
    return 0 if ok else 1


def entry():
    os.nice(10)  # proofs give way to everything else on the machine
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, stop_all)
    try:
        sys.exit(main())
    except Fail as e:
        print(f"FAIL {e}")
        sys.exit(1)
