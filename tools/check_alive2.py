"""Validate individual scalar rewrites, with one explicit Alive2 function pair per file."""

import argparse
import json
import re
import subprocess
from pathlib import Path

from soundlib.ir import arbitrary_poison, legalize

from .check_rewrites import isolated_operations
from .llvm_oracle import OPERATIONS

WIDTHS = (1, 4, 8, 16, 32, 64)


def reference(operation, w):
    """Total integer specification. If the original would be poison, return the supplied choice."""
    op, *flags = operation.split()
    t, wide = f"i{w}", f"i{2 * w}"
    lines = [f"  %value = {op} {t} %a, %b"]
    tests = []
    # Compute overflow independently of the generated predicates. A product of two
    # w-bit operands and all in-range left shifts fit at double width.
    for flag in flags:
        if flag == "exact":
            lines += [
                f"  %power = shl {t} 1, %b",
                f"  %mask = sub {t} %power, 1",
                f"  %low = and {t} %a, %mask",
                f"  %lost = icmp ne {t} %low, 0",
            ]
            tests.append("%lost")
            continue
        ext = "sext" if flag == "nsw" else "zext"
        count_ext = "zext" if op == "shl" else ext
        n = f"%{flag}"
        lines += [
            f"  {n}.a = {ext} {t} %a to {wide}",
            f"  {n}.b = {count_ext} {t} %b to {wide}",
            f"  {n}.full = {op} {wide} {n}.a, {n}.b",
        ]
        if flag == "nuw":
            lines += [
                f"  {n}.high = lshr {wide} {n}.full, {w}",
                f"  {n}.bad = icmp ne {wide} {n}.high, 0",
            ]
        else:
            lines += [
                f"  {n}.back = sext {t} %value to {wide}",
                f"  {n}.bad = icmp ne {wide} {n}.full, {n}.back",
            ]
        tests.append(n + ".bad")
    bad = tests[0] if tests else "false"
    if len(tests) == 2:
        lines.append(f"  %either = or i1 {tests[0]}, {tests[1]}")
        bad = "%either"
    if op in ("shl", "lshr", "ashr"):
        # Select hides any out-of-range intermediate shifts, even in the predicate.
        lines += [f"  %far = icmp uge {t} %b, {w}", f"  %invalid = select i1 %far, i1 true, i1 {bad}"]
        bad = "%invalid"
    return lines + [f"  %result = select i1 {bad}, {t} %choice, {t} %value", f"  ret {t} %result"]


def pair(op, w):
    t = f"i{w}"
    args = f"{t} noundef %a, {t} noundef %b"
    if op.endswith(".sat"):
        intrinsic = f"@llvm.{op}.{t}"
        decl = f"declare {t} {intrinsic}({t}, {t})"
        call = f"  %v = call {t} {intrinsic}({t} %a, {t} %b)"
        src = f"define {t} @src({args}) {{\n{call}\n  ret {t} %v\n}}\n"
        # Alive2 compares one function at a time. Verify the actual helper body
        # and separately require the call to pass exactly the original operands.
        rewritten = legalize(decl + "\n" + src)
        helper = intrinsic.replace("@llvm.", "@sound.")
        wrapper = src.replace(intrinsic, helper)
        header = f"define {t} {helper}({t} %a, {t} %b)"
        if not rewritten.startswith(wrapper + header):
            raise ValueError(f"unexpected saturation wrapper for {intrinsic}")
        target = rewritten.removeprefix(wrapper).replace(header, f"define {t} @tgt({args})", 1)
        return decl + "\n" + src + target

    args += f", {t} noundef %choice"
    source = "\n".join([f"define {t} @src({args}) {{", *reference(op, w), "}", ""])
    original = f"define {t} @tgt({args}) {{\n  %v = {op} {t} %a, %b\n  ret {t} %v\n}}\n"
    changed, widths = isolated_operations(legalize(original), 1)
    supplier = f"{t} @sound_poison_{t}()"
    if widths != [str(w)] or changed.count("call " + supplier) != 1:
        raise ValueError(f"expected one poison source for {op} {t}")
    # Parameterize the generated call with an arbitrary defined bit pattern.
    target = changed.replace("call " + supplier, f"or {t} %choice, 0").replace("declare " + supplier, "")
    return source + target


def contexts(w):
    """Check production guards in context against the original LLVM, including UB at noundef returns."""
    t = f"i{w}"
    prefix = f"  %a = add nuw {t} %x, 1\n"
    mask = f"  %r = and {t} %a, 0"
    cond = f"  %ok = icmp ult {t} %x, -1\n"
    join = cond + "  br i1 %ok, label %yes, label %no\nyes:\n  br label %join\nno:\n  br label %join\njoin:\n"
    bodies = {
        "mask": prefix + mask,
        "select": prefix + cond + f"  %r = select i1 %ok, {t} %a, {t} 0",
        "phi": prefix + join + f"  %r = phi {t} [ %a, %yes ], [ 0, %no ]",
        "phi_escape": prefix + join + f"  %v = phi {t} [ 0, %yes ], [ %a, %no ]\n  %r = and {t} %v, 0",
        "chain": prefix + f"  %b = add nuw {t} %a, 1\n  %r = and {t} %b, 0",
        "multiple": prefix + f"  %b = sub nuw {t} %x, 1\n  %r = xor {t} %a, %b",
        "shift": f"  %a = lshr exact {t} %x, %x\n" + mask,
    }
    for name, body in bodies.items():
        count = 2 if name in ("chain", "multiple") else 1
        args = ", ".join([f"{t} noundef %x", *(f"{t} noundef %choice{i}" for i in range(count))])
        src = f"define noundef {t} @src({args}) {{\nentry:\n{body}\n  ret {t} %r\n}}\n"
        tgt, widths = arbitrary_poison(legalize(src.replace("@src(", "@tgt(")))
        supplier = f"{t} @sound_poison_{t}()"
        if widths != [str(w)] or tgt.count("call " + supplier) != count or tgt.count("udiv i8 1, %sound.exit.") != 1:
            raise ValueError(f"missing rewrite or exit check in {name} {t}")
        for i in range(count):
            tgt = tgt.replace("call " + supplier, f"or {t} %choice{i}, 0", 1)
        yield f"context_{name}_{t}", src + tgt.replace("declare " + supplier, "")


def controls():
    # Corrupt only the candidate. The choice mutation is invisible for both
    # zero and all ones, the two replacements exercised by the native tests.
    for name, op, w, old, new in (
        ("choice", "add nuw", 64, "or i64 %choice, 0", "ashr i64 %choice, 1"),
        ("shift", "lshr exact", 8, "or i1 %sound.v.far, %sound.v.exactn", "or i1 %sound.v.far, false"),
        ("saturation", "sadd.sat", 8, "i8 -128, i8 127", "i8 -128, i8 126"),
    ):
        src, sep, tgt = pair(op, w).partition("@tgt(")
        if tgt.count(old) != 1:
            raise ValueError(f"cannot apply {name} control")
        yield name, src + sep + tgt.replace(old, new), "mismatch"

    # The arithmetic result is masked to zero. Removing the output guard
    # makes the overflow case defined, which only reverse refinement catches.
    mask = dict(contexts(8))["context_mask_i8"]
    broken, count = re.subn(r"udiv i8 1, %sound\.exit\.\d+\.ok", "udiv i8 1, 1", mask)
    if count != 1:
        raise ValueError("could not disable the output guard")
    yield "exit", broken, "unguarded"

    # Removing nuw refines the source but cannot be justified in reverse.
    yield (
        "direction",
        """define i8 @src(i8 noundef %a, i8 noundef %b) {
  %v = add nuw i8 %a, %b
  ret i8 %v
}
define i8 @tgt(i8 noundef %a, i8 noundef %b) {
  %v = add i8 %a, %b
  ret i8 %v
}
""",
        "reverse",
    )


def verdict(code, log):
    """alive-tv v21 can exit zero on an incorrect or inconclusive transformation."""
    if code or log.count("=>") != 1 or "WARNING:" in log or "Summary:" in log:
        return "failed"
    if not re.search(r"^define i\d+ @src\(", log, re.M) or not re.search(r"^=>\ndefine i\d+ @tgt\(", log, re.M):
        return "failed"
    forward = "Transformation seems to be correct!"
    reverse = "These functions seem to be equivalent!"
    if log.rstrip().endswith(forward + "\n\n" + reverse) and "ERROR:" not in log:
        return "equivalent"
    if log.count("ERROR:") != 1 or "\nExample:\n" not in log:
        return "failed"
    if (
        forward + "\n\nReverse transformation doesn't verify!\n\nERROR: Source is more defined than target\n" in log
        and "return = UB triggered!" in log
    ):
        return "unguarded"
    if "\nSource value:" not in log or "\nTarget value:" not in log:
        return "failed"
    if "Transformation doesn't verify!\n\nERROR: Value mismatch\n" in log:
        return "mismatch"
    if forward + "\n\nReverse transformation doesn't verify!\n\nERROR: Target is more poisonous than source\n" in log:
        return "reverse"
    return "failed"


def validate(tool, out, name, ir, expected):
    path = out / (name + ".ll")
    path.write_text(ir)
    cmd = [tool, "--always-verify", "--bidirectional", "--smt-to=30000", path]
    try:
        proc = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90, check=False)
        log = proc.stdout
        actual = verdict(proc.returncode, log)
    except subprocess.TimeoutExpired as exc:
        log = (exc.stdout or b"").decode(errors="replace") + "\nProcess timed out\n"
        actual = "timeout"
    path.with_suffix(".log").write_text(log)
    if actual != expected:
        print(f"FAIL {name} expected {expected}, got {actual}\n{log[-900:]}", flush=True)
    return {"expected": expected, "actual": actual}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alive-tv", default=".sound/alive2/alive-tv")
    parser.add_argument("--out", type=Path, default=Path("results/alive2"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    summary = args.out / "summary.json"
    summary.unlink(missing_ok=True)
    version = subprocess.check_output([args.alive_tv, "--version"], text=True, timeout=10).strip()
    if not re.search(r"LLVM version 21\.", version):
        raise SystemExit(f"expected LLVM 21, got {version}")
    checks = {}
    for w in WIDTHS:
        for op in OPERATIONS:
            name = f"{op.replace(' ', '_')}_i{w}"
            checks[name] = validate(args.alive_tv, args.out, name, pair(op, w), "equivalent")
        print(f"Checked {len(OPERATIONS)} operation variants at i{w}", flush=True)
    if len(checks) != 126:
        raise SystemExit("incomplete operation matrix")
    for w in (8, 32, 64):
        for name, ir in contexts(w):
            checks[name] = validate(args.alive_tv, args.out, name, ir, "equivalent")
    if len(checks) != 147:
        raise SystemExit("incomplete context matrix")
    for name, ir, expected in controls():
        checks["control_" + name] = validate(args.alive_tv, args.out, "control_" + name, ir, expected)
    ok = len(checks) == 152 and all(c["actual"] == c["expected"] for c in checks.values())
    summary.write_text(json.dumps({"ok": ok, "version": version, "checks": checks}, indent=2) + "\n")
    if not ok:
        raise SystemExit("Alive2 validation failed")
    print("PASS 126 scalar and 21 contextual equivalence checks and 5 counterexample controls")


if __name__ == "__main__":
    main()
