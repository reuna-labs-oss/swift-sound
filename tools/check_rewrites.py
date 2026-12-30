"""Execute generated scalar LLVM before and after Sound's proof rewrites on the host."""

import argparse
import ctypes
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from soundlib.common import ROOT, SWIFT_BIN
from soundlib.ir import arbitrary_poison, legalize

from .llvm_oracle import OPERATIONS, defined_cases, operands, result

WIDTHS = (1, 4, 8, 16, 32, 64)


def symbol(op, w):
    return op.replace(" ", "_").replace(".", "_") + f"_{w}"


def module():
    # Use the same i64 ABI on both hosts, even for i1 and other sub-byte values.
    lines = [(ROOT / "tests/rewrites/defined.ll").read_text()]
    for w in WIDTHS:
        for op in OPERATIONS:
            if op.endswith(".sat"):
                fn = f"@llvm.{op}.i{w}"
                lines.append(f"declare i{w} {fn}(i{w}, i{w})")
                instruction = f"call i{w} {fn}(i{w} %x, i{w} %y)"
            else:
                instruction = f"{op} i{w} %x, %y"
            lines += [
                f"define i64 @{symbol(op, w)}(i64 %a, i64 %b) {{",
                f"  %x = trunc i64 %a to i{w}" if w < 64 else "  %x = add i64 %a, 0",
                f"  %y = trunc i64 %b to i{w}" if w < 64 else "  %y = add i64 %b, 0",
                f"  %v = {instruction}",
                f"  %out = zext i{w} %v to i64" if w < 64 else "  %out = add i64 %v, 0",
                "  ret i64 %out",
                "}",
            ]
    return "\n".join(lines) + "\n"


def isolated_operations(strict, expected):
    """Observe the chosen bits in synthetic scalar fixtures, even when the original
    return would be poison. Production verification always retains the exit checks."""
    changed, widths = arbitrary_poison(strict)
    changed, count = re.subn(
        r"^  (%sound\.exit\.\d+)\.ok = select i1 %sound\.live\.\d+, i8 0, i8 1\n"
        r"  \1 = udiv i8 1, \1\.ok\n(?=  ret i\d+ )",
        "",
        changed,
        flags=re.M,
    )
    if count != expected or "%sound.exit." in changed:
        raise ValueError(f"expected {expected} isolated scalar returns, found {count}")
    return changed, widths


def rewrite(source):
    strict = legalize(source)
    # Two identical native results prove nothing if the rewrite no longer fires.
    for needle in ("getelementptr i8, ptr %base, i64 -4", "insertelement <4 x i8> poison", "load i1,", "@second(i64 poison"):
        if needle not in source or needle in strict:
            raise ValueError(f"missing rewrite for {needle}")
    if any("@llvm." in line and ".sat." in line for line in strict.splitlines()):
        raise ValueError("saturating intrinsic was not rewritten")
    changed, widths = isolated_operations(strict, 17 * len(WIDTHS))
    if set(map(int, widths)) != set(WIDTHS):
        raise ValueError(f"missing poison rewrites, got widths {widths}")
    for w in WIDTHS:
        if changed.count(f"call i{w} @sound_poison_i{w}()") != 17:
            raise ValueError(f"expected all 17 poison rewrites at i{w}")
    return changed


def bind_poison(text, fill):
    # Replace only the external supplier of arbitrary bits. Leave the generated
    # predicates, selects and calculations exactly as SAW receives them.
    for w in WIDTHS:
        signature = f"i{w} @sound_poison_i{w}()"
        if text.count(f"declare {signature}") != 1:
            raise ValueError(f"expected one declaration of {signature}")
        text = text.replace(f"declare {signature}", f"define {signature} {{\n  ret i{w} {fill}\n}}")
    return text


def compile_ir(directory, name, text):
    path = directory / (name + ".ll")
    path.write_text(text)
    lib = directory / (name + (".dylib" if sys.platform == "darwin" else ".so"))
    cmd = [SWIFT_BIN / "clang", "-O0", "-fPIC", "-Wno-override-module"]
    if sys.platform == "darwin":
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
        cmd += ["-dynamiclib", "-isysroot", sdk]
    else:
        cmd += ["-shared", "-Wl,-z,defs"]
    subprocess.run([*cmd, path, "-o", lib], check=True, timeout=60)
    return ctypes.CDLL(str(lib))


def function(lib, name):
    fn = getattr(lib, name)
    fn.argtypes = [ctypes.c_uint64, ctypes.c_uint64]
    fn.restype = ctypes.c_uint64
    return fn


class Mismatch(Exception):
    pass


def compare(libraries, op, w, pairs):
    original, zero, ones = (function(lib, symbol(op, w)) for lib in libraries)
    poison = 0
    for a, b in pairs:
        expected = result(op, w, a, b)
        if expected is None:
            # Native execution cannot tell us what poison means. Never ask the
            # original for a result here. Both choices must flow to the output.
            poison += 1
            want = (0, (1 << w) - 1)
            got = (zero(a, b), ones(a, b))
        else:
            want = (expected,) * 3
            got = (original(a, b), zero(a, b), ones(a, b))
        if got != want:
            raise Mismatch(f"{op} i{w} ({a}, {b}) expected {want}, got {got}")
    return {"defined": len(pairs) - poison, "poison": poison}


def check_defined(libs):
    counts = Counter()
    for name, a, b, expected in defined_cases():
        for lib in libs:
            got = function(lib, name)(a, b)
            if got != expected:
                raise Mismatch(f"{lib._name} {name}({a}, {b}) expected {expected}, got {got}")
        counts[name] += 1
    if counts != {"offset": 16, "broadcast": 1024, "bit": 2, "ignored": 4}:
        raise ValueError(f"incomplete fixture coverage {counts}")
    return dict(counts)


def controls(directory, libs, changed):
    # Corrupt only the rewritten copy. Compilation failures must never count as detections.
    mutations = [
        ("add nuw", (255, 1), "%sound.v.o = or i1 %sound.v.uo, %sound.v.uo", "%sound.v.o = or i1 false, false"),
        ("lshr exact", (3, 1), "or i1 %sound.v.far, %sound.v.exactn", "or i1 %sound.v.far, false"),
        ("sadd.sat", (127, 1), "i8 -128, i8 127", "i8 -128, i8 126"),
    ]
    detected = []
    for op, _, old, new in mutations:
        target = "i8 @sound.sadd.sat.i8" if op == "sadd.sat" else "i64 @" + symbol(op, 8)
        start = changed.index(f"define {target}(")
        end = changed.index("\n}", start)
        if changed[start:end].count(old) != 1:
            raise ValueError(f"cannot apply control for {op}")
        changed = changed[:start] + changed[start:end].replace(old, new) + changed[end:]
    broken = compile_ir(directory, "broken", bind_poison(changed, -1))
    for op, pair, _, _ in mutations:
        try:
            compare([libs[0], libs[1], broken], op, 8, [pair])
        except Mismatch as error:
            detected.append(str(error))
            print(f"DETECTED {error}")
        else:
            raise ValueError(f"missed control for {op}")
    return detected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    if len(set(OPERATIONS)) != 21:
        raise ValueError("expected 21 different integer operations")
    source = module()
    changed = rewrite(source)
    checks = {}
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        libs = [
            compile_ir(d, "original", source),
            compile_ir(d, "zero", bind_poison(changed, 0)),
            compile_ir(d, "ones", bind_poison(changed, -1)),
        ]
        defined = check_defined(libs)
        print(f"PASS defined fixtures {defined}")
        for w in WIDTHS:
            pairs = operands(w)
            if len(pairs) < (1 << (2 * w) if w <= 8 else 700):
                raise ValueError(f"incomplete operand coverage at i{w}")
            for op in OPERATIONS:
                checks[symbol(op, w)] = compare(libs, op, w, pairs)
            print(f"PASS i{w}  {len(OPERATIONS)} operations x {len(pairs)} operand pairs")
        detected = controls(d, libs, changed)
    total = sum(case["defined"] + case["poison"] for case in checks.values())
    print(f"PASS {total} integer cases, {sum(defined.values())} fixture cases, {len(detected)} controls detected")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps({"host": sys.platform, "checks": checks, "fixtures": defined, "controls": detected}, indent=2) + "\n"
        )


if __name__ == "__main__":
    main()
