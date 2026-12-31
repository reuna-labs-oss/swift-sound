"""Check shared fixtures in LemmaSwift and optionally Sound. Requires lemmaswift and Dafny."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Only mutations inside selected functions are obligations for Dafny.
CASES = {
    ROOT / "examples/lemmaswift": {"expired": "mayCommit"},
    ROOT / "tests/interop/bounds": {"lower-limit": "clamp", "delegation": "allowed"},
}


def check_sound(directory, spec, arch, mode, digest):
    report = directory / "sound.json"
    subprocess.run(
        [ROOT / "sound", "all", directory, "--mode", mode, "--arch", arch, "--opt", "Osize", "--lemmaswift-extract", "--json", report],
        cwd=ROOT,
        env=dict(os.environ, SOUND_BUILD=str(directory.parent / "build")),
        check=True,
        timeout=600,
    )
    data = json.loads(report.read_text())
    name = directory.name
    entries = spec["unit"]["lemmaswift"]
    prefix = f"{name}/{mode}/{arch}"
    expected = {
        f"gate/{prefix}",
        f"deliver/{prefix}/Osize",
        *(f"checked/{prefix}/{inner}" for inner in entries),
        *(f"prove/{prefix}/Osize/{wrapper}" for wrapper in entries.values()),
        *(f"mutant/{name}/{m['name']}" for m in spec["mutant"]),
    }
    results = data["results"]
    missing = [k for k in expected if results.get(k, {}).get("status") != "PASS"]
    if data["ok"] is not True or missing:
        raise SystemExit(f"Missing successful Sound checks: {missing}")
    (extraction,) = data["lemmaswift_extraction"].values()
    if extraction["sha256"] != digest or set(extraction["functions"]) != set(entries) or data["lemmaswift_exports"] != {name: entries}:
        raise SystemExit("Sound checked a different source or function selection")
    return {"results": results, "extraction": extraction, "tools": data["tools"]}


def check(case, mutants, triple, arch, sound):
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp) / case.name
        shutil.copytree(case / "Core", directory / "Core")
        shutil.copyfile(case / "sound.toml", directory / "sound.toml")
        spec = tomllib.loads((directory / "sound.toml").read_text())
        config = (case / "lemmaswift.toml").read_text()
        if triple:
            config += f'compilerArguments = ["-target", "{triple}", "-enable-experimental-feature", "Embedded", "-Osize"]\n'
        (directory / "lemmaswift.toml").write_text(config)
        print(f"{case.name} on {triple or 'host'}", flush=True)
        path = directory / "Core/Policy.swift"
        original = path.read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        cmd = ["lemmaswift", "check", "--config", "lemmaswift.toml"]
        result = subprocess.run(cmd, check=False, cwd=directory, capture_output=True, text=True, timeout=180)
        log = result.stdout + result.stderr
        summary = re.search(r"Dafny program verifier finished with [1-9][0-9]* verified, 0 errors", log)
        if result.returncode or not summary or path.read_bytes() != original:
            raise SystemExit(f"Expected a successful Dafny proof on the original source\n{log}")
        generated = (directory / "Proofs/Policy.dfy.gen").read_text()
        entries = spec["unit"]["lemmaswift"]
        for name in entries:
            method = generated.partition(f"method {name}(")[2].partition("{")[0]
            if "ensures " not in method:
                raise SystemExit(f"Missing postcondition for {name}")
        evidence = check_sound(directory, spec, arch, "embedded" if triple else "standard", digest) if sound else None
        changes = {m["name"]: m for m in spec["mutant"]}
        for name, function in mutants.items():
            change = changes[name]
            source = original.decode()
            if source.count(change["find"]) != 1 or entries[function] != change["kills"]:
                raise SystemExit(f"Ambiguous mutation {name}")
            path.write_text(source.replace(change["find"], change["replace"]))
            result = subprocess.run(cmd, check=False, cwd=directory, capture_output=True, text=True, timeout=180)
            log = result.stdout + result.stderr
            if result.returncode <= 0 or "a postcondition could not be proved" not in log or f"Swift: {function}" not in log:
                raise SystemExit(f"Expected a Dafny postcondition failure on {name}\n{log}")
            print(f"Dafny rejected {name} in {function}", flush=True)
        return {
            "unit": case.name,
            "target": triple or "host",
            "arch": arch,
            "sha256": digest,
            "exports": entries,
            "lemmaswift": {"summary": summary.group(), "refuted": mutants},
            "sound": evidence,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedded", action="store_true", help="also try experimental Embedded compiler contexts")
    parser.add_argument("--sound", action="store_true", help="also require Sound extraction agreement and Osize proofs")
    parser.add_argument("--json", type=Path, help="write the combined results")
    args = parser.parse_args()
    contexts = [(None, "arm64" if platform.machine() in ("aarch64", "arm64") else "x86_64")]
    if args.embedded:
        contexts.extend([("x86_64-unknown-none-elf", "x86_64"), ("aarch64-none-none-elf", "arm64")])
    if args.json:
        args.json.write_text('{"schema": 1, "ok": false}\n')
    cases = [check(case, mutants, target, arch, args.sound) for target, arch in contexts for case, mutants in CASES.items()]
    if args.json:
        args.json.write_text(json.dumps({"schema": 1, "ok": True, "cases": cases}, indent=2) + "\n")
