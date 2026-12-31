"""Run the other verifier independently. Requires a local lemmaswift and Dafny."""

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/lemmaswift"


def check(triple):
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        shutil.copytree(EXAMPLE / "Core", directory / "Core")
        config = (EXAMPLE / "lemmaswift.toml").read_text()
        if triple:
            config += f'compilerArguments = ["-target", "{triple}", "-enable-experimental-feature", "Embedded", "-Osize"]\n'
        (directory / "lemmaswift.toml").write_text(config)
        print(f"LemmaSwift on {triple or 'host'}", flush=True)
        cmd = ["lemmaswift", "check", "--config", "lemmaswift.toml"]
        subprocess.run(cmd, cwd=temp, check=True, timeout=180)
        generated = (directory / "Proofs/Policy.dfy.gen").read_text()
        if "method mayCommit(" not in generated or "ensures " not in generated:
            raise SystemExit("Missing policy contract in the generated Dafny")
        path = directory / "Core/Policy.swift"
        source = path.read_text()
        path.write_text(source.replace("return current == reserved && now < expiry", "return current == reserved && now <= expiry"))
        result = subprocess.run(cmd, check=False, cwd=temp, capture_output=True, text=True, timeout=180)
        log = result.stdout + result.stderr
        if not result.returncode or "a postcondition could not be proved" not in log or "Swift: mayCommit" not in log:
            raise SystemExit(f"Expected a Dafny postcondition failure on the expiry mutant\n{log}")
        print("Dafny rejected the expiry mutant", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedded", action="store_true", help="also try experimental Embedded compiler contexts")
    args = parser.parse_args()
    check(None)
    if args.embedded:
        for target in ("x86_64-unknown-none-elf", "aarch64-none-none-elf"):
            check(target)
