"""LLVM IR: slicing, the IR gate, and the rewrites applied to SAW's copy."""

import re
from pathlib import Path
from typing import Any

from .common import SWIFT_BIN, Fail, run

REG = r"%(?:\"[^\"]*\"|[-$._A-Za-z0-9]+)"
NAME = r'@(?:"[^"]*"|[-$._A-Za-z0-9]+)'


def unnamed(text):
    """LLVM leaves functions without a name (@0, @1) when it merges equal ones. SAW finds a function by its
    name, so to it they are all one function, the last. Each gets a name; assemble() refuses one without."""
    return re.sub(r'"(?:[^"\\]|\\.)*"|@(\d+)\b', lambda m: m[0] if m[1] is None else f"@sound.unnamed.{m[1]}", text)


class Module:
    """A textual split of a .ll file into top-level entities. Function bodies are not edited, except that
    a function without a name gets one."""

    def __init__(self, text):
        text = unnamed(text)
        self.funcs, self.decls, self.globals, self.other = {}, {}, {}, []
        cur, name = None, None
        for line in text.splitlines():
            if cur is not None:
                cur.append(line)
                if line == "}":
                    self.funcs[name] = "\n".join(cur)
                    cur = None
            elif line.startswith("define "):
                name = re.search(NAME + r"(?=\()", line).group(0)
                cur = [line]
            elif line.startswith("declare "):
                self.decls[re.search(NAME + r"(?=\()", line).group(0)] = line
            elif re.match(NAME + r" = ", line):
                self.globals[re.match(NAME, line).group(0)] = line
            elif re.match(r"^(source_filename|target |%|\$|attributes #|!\d+ = )", line):
                self.other.append(line)
            # Named metadata and comments are dropped: they carry no semantics for a
            # retained body, and they are what keeps unreachable runtime metadata alive.
        if cur is not None:
            raise Fail("slicer: unterminated function")

    @staticmethod
    def refs(body):
        return set(re.findall(NAME, re.sub(r'c"(?:[^"\\]|\\.)*"', "", body)))

    def reach(self, roots):
        seen, todo = [], list(roots)
        while todo:
            n = todo.pop()
            if n in seen:
                continue
            seen.append(n)
            text = self.funcs.get(n) or self.globals.get(n) or ""
            if n in self.funcs or n in self.globals:
                todo += sorted(self.refs(text) - {n})
            elif n not in self.decls:
                raise Fail(f"slicer: undefined reference {n}")
        return set(seen)

    def slice(self, roots):
        keep = self.reach(roots)
        meta = [l for l in self.other if not l.startswith("!") or not (self.refs(l) - keep)]
        meta = [l for l in meta if not l.startswith("$") or "@" + l[1:].split(" = ")[0] in keep]
        parts = meta + [self.globals[n] for n in self.globals if n in keep]
        parts += [self.funcs[n] for n in self.funcs if n in keep]
        parts += [self.decls[n] for n in self.decls if n in keep]
        return "\n".join(parts) + "\n", keep


IR_OPS = {
    "add",
    "sub",
    "mul",
    "udiv",
    "sdiv",
    "urem",
    "srem",
    "and",
    "or",
    "xor",
    "shl",
    "lshr",
    "ashr",
    "icmp",
    "select",
    "phi",
    "br",
    "switch",
    "ret",
    "unreachable",
    "alloca",
    "load",
    "store",
    "getelementptr",
    "trunc",
    "zext",
    "sext",
    "freeze",
    "extractvalue",
    "insertvalue",
    "bitcast",
    "extractelement",
    "insertelement",
    "shufflevector",
    "call",
}


IR_INTRINSICS = re.compile(
    r"""@llvm\.(trap|expect\.i\d+|assume|lifetime\.(start|end)\.p0|mem(cpy|move)\.p0\.p0\.i\d+
|memset\.p0\.i\d+|[us](add|sub|mul)\.with\.overflow\.i\d+|[us](min|max)\.i\d+|[us](add|sub)\.sat\.i\d+
|experimental\.noalias\.scope\.decl|ctpop\.i\d+|ct[lt]z\.i\d+|bswap\.i\d+|fsh[lr]\.i\d+|vector\.reduce\.(and|or|xor|add|[us]min|[us]max)\.v\d+i\d+)$""",
    re.X,
)


STATE = re.compile(r" = (?:(?:linkonce_odr|weak_odr|internal|private|hidden|protected|local_unnamed_addr|unnamed_addr|dso_local) )*global ")


# With `heap`: what the Embedded runtime needs to allocate, count references and free. The runtime is part
# of the module, so its code is proved with the rest. Counts are atomic there; see single_threaded().
HEAP_DECLS = {"@posix_memalign", "@free"}
# The storage every empty array shares, and the class of constant arrays. Neither is counted or freed, so
# they are constants in SAW's copy, and a write to one is refused.
HEAP_STATE = {'@"$es23_swiftEmptyArrayStorageSi_S3itvp"', '@"$es20__StaticArrayStorageCN"'}
ADDR = rf"(?:{REG}|{NAME}|getelementptr [\w ]*\([^()]*\))"
HEAP_OP = re.compile(
    "|".join(
        (
            rf"(?:{REG} = )?load atomic i(?:32|64), ptr {ADDR} ",
            rf"store atomic i(?:32|64) \S+, ptr {ADDR} ",
            rf"{REG} = atomicrmw (?:add|sub) ptr {ADDR}, i(?:32|64) \d+ ",
            rf"{REG} = ptrtoint ptr {REG} to i(?:32|64)$",
            rf"{REG} = inttoptr i(?:32|64) {REG} to ptr$",
        )
    )
)
RELEASE = re.compile(rf"(?:tail )?call (?:swiftcc )?void {REG}\(ptr [^,()]*{REG}\)")  # no swiftcc on RISC-V


GROWS = "an allocation inside a loop: the proof's cost grows exponentially with the number of rounds. Fill an array of a fixed size by index, and shorten it once with removeLast"


def allocation_in_loop(mod, keep):
    """Every allocation that may or may not happen doubles the heaps SAW keeps apart. A few in a row are
    harmless; in a loop they multiply: a filter over 3 bytes did not finish. Refused, instead of a timeout."""
    refs = {n: mod.refs(mod.funcs[n].split("\n", 1)[1]) for n in keep if n in mod.funcs}
    grows = {"@posix_memalign"}
    while more := {n for n, r in refs.items() if n not in grows and r & grows}:
        grows |= more
    for n in grows & set(refs):
        blocks, here = {}, "entry"
        for l in mod.funcs[n].splitlines()[1:]:
            if m := re.match(r'^("[^"]*"|[-$._A-Za-z0-9]+):', l):
                here = m[1]
            to, calls = blocks.setdefault(here, (set(), []))
            to |= {x.strip("%") for x in re.findall(rf"label ({REG})", l)}
            calls += [c for c in re.findall(rf"call [^\n]*?({NAME})\(", l) if c in grows]
        for b, (_, calls) in blocks.items():
            seen, todo = set(), [b] if calls else []
            while todo:
                for x in blocks.get(todo.pop(), (set(), []))[0] - seen:
                    seen.add(x)
                    todo.append(x)
            if b in seen:
                raise Fail(f"ir gate: {n}: {GROWS}")


def gate_ir(mod, keep, allow=(), state=False, heap=False):
    """state: variables are allowed, for a model of the environment"""
    if heap:
        allow = set(allow) | HEAP_DECLS
    calls = {}
    for n in keep:
        if n in mod.globals:
            if " constant " not in mod.globals[n] and not (state and STATE.search(mod.globals[n])) and not (heap and n in HEAP_STATE):
                raise Fail(
                    f"ir gate: mutable or external global {n}"
                    + (" (an Array: heap = true allows it in Embedded mode)" if n in HEAP_STATE else "")
                )
            if re.search(r"\bexternal\b", mod.globals[n]):
                raise Fail(f"ir gate: external global {n} (runtime or another module)")
        elif n in mod.decls:
            if n not in allow and not IR_INTRINSICS.match(n):
                what = (
                    " (memory from the heap, for a class, an Array or a closure that is kept; heap = true allows an Array in Embedded mode)"
                    if re.search(r"swift_(alloc|initStack|retain|release|dealloc|isUnique|bridgeObject)|posix_memalign|@free$", n)
                    else ""
                )
                raise Fail(f"ir gate: call leaves the core: {n}{what}")
        else:
            body = mod.funcs[n]
            calls[n] = mod.refs(body) & set(mod.funcs) - ({n} if body.count(n) == 1 else set())
            for line in body.splitlines()[1:-1]:
                s = line.split(" ;")[0].strip()
                if not s or s.endswith(":") or s[0] in "];" or re.match(r"^(i\d+ -?\d+, label|#dbg_)", s):
                    continue
                if heap and (HEAP_OP.match(s) or (n.startswith("@swift_release") and RELEASE.match(s))):
                    continue
                if HEAP_OP.match(s):
                    raise Fail(
                        f"ir gate: {n}: outside the subset: {s[:90]} (if this comes from an Array: heap = true allows it in Embedded mode)"
                    )
                op = re.sub(r"^%[^=]+ = ", "", s)
                op = re.sub(r"^(tail|musttail|notail) ", "", op).split()[0]
                if op not in IR_OPS:
                    raise Fail(f"ir gate: {n}: instruction '{op}' is outside the subset")
                if op == "call" and (" asm " in s or not re.search(NAME + r"\(", s)):
                    raise Fail(f"ir gate: {n}: indirect call or inline asm")
                if re.match(rf"store ptr inttoptr \(i\d+ 1 to ptr\), ptr {REG}(, |$)", s):
                    continue  # `throw`: a mark that is never followed as an address
                if re.search(r"\b(atomic|volatile|ptrtoint|inttoptr|addrspacecast|float|double|half|fp128)\b", re.sub(r'@"[^"]*"', "", s)):
                    raise Fail(f"ir gate: {n}: outside the subset: {s[:90]}")
    # Recursion: any cycle in the call graph.
    state = {}

    def visit(n):
        state[n] = 1
        for c in calls.get(n, ()):
            if state.get(c) == 1:
                raise Fail(f"ir gate: recursion through {c}")
            if c not in state:
                visit(c)
        state[n] = 2

    for n in calls:
        if n not in state:
            visit(n)
    if heap:
        allocation_in_loop(mod, keep)


# LLVM may compute `level + 1` before the check that guards it and mark it `nuw`: the result is
# poison when it wraps, and unused in that case. SAW treats creating poison as an error, which
# refuses correct code; its enable_lax_arithmetic ignores the flags, which accepts code that
# returns poison. Here a flagged add/sub/mul yields an ARBITRARY value when it overflows, and
# the contract must hold for all of them. Also track whether the chosen bits stand for
# poison. Even a contract satisfied by every choice cannot justify a poisoned output.


DATA_OPS = {
    "phi",
    "zext",
    "sext",
    "trunc",
    "and",
    "or",
    "xor",
    "add",
    "sub",
    "mul",
    "shl",
    "lshr",
    "ashr",
    "icmp",
    "insertvalue",
    "extractvalue",
}


def write_only_out(define, lines, store):
    """`store iN %v, ptr %p` where %p is a noalias parameter that nothing else in the body mentions:
    the value leaves the function there and is judged by the contract, never read back."""
    m = re.match(rf"\s*store i\d+ {REG}, ptr ({REG})(?:, |$)", store)
    if not m or not re.search(rf"\bnoalias\b[^,]* {re.escape(m.group(1))}[,)]", plain_attrs(define)):
        return False
    return all(l is store or m.group(1) not in re.findall(REG, l) for l in lines)


# Only canonical scalar operands. In particular, duplicating an undef operand or
# condition could let the value and its definedness check see different choices.
SCALAR = rf"(?:{REG}|-?\d+|true|false|zeroinitializer)"
SHIFT = re.compile(rf"\s+({REG}) = (shl|lshr|ashr)((?: nuw| nsw| exact)*) i(\d+) ({SCALAR}), ({SCALAR})(?:, !.*)?$")
ARITH = re.compile(rf"\s+({REG}) = (add|sub|mul)((?: nuw| nsw)+) i(\d+) ({SCALAR}), ({SCALAR})(?:, !.*)?$")
SELECT = re.compile(rf"select i1 ({SCALAR}), i\d+ ({SCALAR}), i\d+ ({SCALAR})(?:, !.*)?$")
EDGE = rf"\[ ({SCALAR}), ({REG}) \]"
PHI = re.compile(rf"phi i\d+ {EDGE}(?:, {EDGE})*(?:, !.*)?$")


def poison_flow(define, lines, candidates):
    """Find every use, including back edges. One unsafe use keeps the producer strict.
    A parallel i1 follows each eligible value up to a return or write-only output."""
    users, rows = {}, {}
    # LLVM allows a quoted local to alias an unquoted one. Do not guess at
    # spelling or escape sequences in a function with quoted locals.
    if any('%"' in l for l in [define, *lines]):
        return {}, {}, {}
    for i, line in enumerate(lines):
        m = re.match(rf"\s*({REG}) = (.*)", line)
        dst, rhs = (m[1], m[2]) if m else (None, line.strip())
        op = rhs.partition(" ")[0]
        refs = set(re.findall(REG, rhs))
        if op == "store" and write_only_out(define, lines, line):
            op = "output"
        rows[i] = dst, rhs, op, refs
        for r in refs:
            users.setdefault(r, []).append(i)

    def walk(reg):
        todo, seen = [reg], set()
        while todo:
            r = todo.pop()
            if r in seen:
                continue
            seen.add(r)
            for i in users.get(r, ()):
                dst, rhs, op, _ = rows[i]
                if op in ("ret", "output", "freeze"):
                    continue
                if op == "select":
                    sel = SELECT.fullmatch(rhs)
                    if not sel or r == sel[1]:
                        return None
                elif op == "phi":
                    if not PHI.fullmatch(rhs):
                        return None
                elif op not in DATA_OPS:
                    return None
                if not dst:
                    return None
                todo.append(dst)
        return seen

    eligible, tracked = {}, set()
    for i, match in candidates.items():
        if flow := walk(match[1]):
            eligible[i] = match
            tracked |= flow
    # Allocate first so a phi can refer to a value defined later, including itself.
    flags = {dst: f"%sound.live.{i}" for i, (dst, _, _, _) in rows.items() if dst in tracked}
    return eligible, *output_checks(rows, flags, eligible)


def output_checks(rows, flags, eligible):
    """Map instruction index to shadow IR. Checks go before exits, definitions after data."""
    before, after = {}, {}
    for i, (dst, rhs, op, refs) in rows.items():
        inputs = [flags[r] for r in sorted(refs & flags.keys())]
        if op in ("ret", "output") and inputs:
            # SAW checks even an unused division for zero, just as in unused_phi_poison.
            if len(inputs) != 1:
                raise Fail("ambiguous operands at poison output check")
            guard = f"%sound.exit.{i}"
            before[i] = [
                f"  {guard}.ok = select i1 {inputs[0]}, i8 0, i8 1",
                f"  {guard} = udiv i8 1, {guard}.ok",
            ]
            continue
        if dst not in flags:
            continue
        name = flags[dst]
        if op == "select":
            cond, yes, no = SELECT.fullmatch(rhs).groups()
            after[i] = [f"  {name} = select i1 {cond}, i1 {flags.get(yes, 'false')}, i1 {flags.get(no, 'false')}"]
        elif op == "phi":
            edges = (f"[ {flags.get(v, 'false')}, {block} ]" for v, block in re.findall(EDGE, rhs))
            after[i] = [f"  {name} = phi i1 " + ", ".join(edges)]
        else:
            if i in eligible:
                inputs.append(poison_name(dst) + ".o")
            # Arithmetic, casts and aggregate operations propagate poison even
            # when the resulting bits no longer depend on the poisoned input.
            after[i] = []
            acc = "false"
            for k, flag in enumerate(inputs):
                result = name if k == len(inputs) - 1 else f"{name}.{k}"
                after[i].append(f"  {result} = or i1 {flag}, {acc}")
                acc = result
    return before, after


def poison_name(reg):
    return "%sound." + reg[1:].replace("$", "_")


def shift_poison(n, op, flags, w, a, b):
    """-> lines that define {n}.w, the shifted value, and {n}.o, whether the shift is poison: by the
    width or more, or losing bits that a flag says are not lost"""
    L = [f"  {n}.far = icmp uge i{w} {b}, {w}", f"  {n}.by = select i1 {n}.far, i{w} 0, i{w} {b}", f"  {n}.w = {op} i{w} {a}, {n}.by"]
    last = f"{n}.far"
    for f, back in (("nuw", "lshr"), ("nsw", "ashr"), ("exact", "shl")):
        if f in flags:
            L += [
                f"  {n}.{f}b = {back} i{w} {n}.w, {n}.by",
                f"  {n}.{f}n = icmp ne i{w} {n}.{f}b, {a}",
                f"  {n}.{f}o = or i1 {last}, {n}.{f}n",
            ]
            last = f"{n}.{f}o"
    return L + [f"  {n}.o = or i1 {last}, {last}"]


def lower_operation(match, intr):
    reg, op, flags, w, a, b = match.groups()
    n = poison_name(reg)
    if op in ("shl", "lshr", "ashr"):
        out = shift_poison(n, op, flags, w, a, b)
    else:
        out = [f"  {n}.w = {op} i{w} {a}, {b}"]
        ov = []
        for f, sgn in (("nuw", "u"), ("nsw", "s")):
            if f in flags:
                fn = f"@llvm.{sgn}{op}.with.overflow.i{w}"
                intr.add((fn, w))
                out += [
                    f"  {n}.{sgn} = call {{ i{w}, i1 }} {fn}(i{w} {a}, i{w} {b})",
                    f"  {n}.{sgn}o = extractvalue {{ i{w}, i1 }} {n}.{sgn}, 1",
                ]
                ov.append(f"{n}.{sgn}o")
        out.append(f"  {n}.o = or i1 {ov[0]}, {ov[-1]}")
    return out + [
        f"  {n}.p = call i{w} @sound_poison_i{w}()",
        f"  {reg} = select i1 {n}.o, i{w} {n}.p, i{w} {n}.w",
    ]


def arbitrary_poison(text):
    """Lower eligible speculative operations and check definedness at every observable exit."""
    out, widths, intr, lines = [], set(), set(), text.splitlines()
    stream = iter(lines)
    for line in stream:
        out.append(line)
        if not line.startswith("define "):
            continue
        body = []
        for instruction in stream:
            if instruction == "}":
                break
            body.append(instruction)
        else:
            raise Fail("unterminated function in poison rewrite")
        candidates = {}
        for i, l in enumerate(body):
            if (m := ARITH.fullmatch(l)) or ((m := SHIFT.fullmatch(l)) and (m[3] or not m[6].isdigit())):
                candidates[i] = m
        eligible, before, after = poison_flow(line, body, candidates) if candidates else ({}, {}, {})
        for i, l in enumerate(body):
            out += before.get(i, [])
            if i in eligible:
                widths.add(eligible[i][4])
                out += lower_operation(eligible[i], intr)
            else:
                out.append(l)
            out += after.get(i, [])
        out.append("}")
    out += [f"declare i{w} @sound_poison_i{w}()" for w in sorted(widths)]
    out += [
        f"declare {{ i{w}, i1 }} {fn}(i{w}, i{w})"
        for fn, w in sorted(intr)
        if f"{fn}(" not in "\n".join(l for l in lines if l.startswith("declare"))
    ]
    return "\n".join(out) + "\n", sorted(widths)


def ir_clang(ll):
    """The toolchain's clang on IR, for the target the IR names. Without -target, clang silently
    retargets the module to the host, so a mismatch is an error here."""
    triple = re.search(r'^target triple = "([^"]+)"', ll.read_text(), re.M)
    if not triple:
        raise Fail(f"{ll.name}: no target triple")
    return [SWIFT_BIN / "clang", "-target", triple.group(1), "-Werror=override-module", "-x", "ir", "-c"]


def splats(text):
    """SAW panics on a poison vector constant, which LLVM uses for the lanes nobody reads when it
    broadcasts a scalar. Fill those lanes with zero, but only where that provably changes nothing:
    the vector is used by nothing except shuffles that read lane 0 alone."""
    lines = text.splitlines()
    start = 0
    for end, l in enumerate(lines):
        if l.startswith("define "):
            start = end
        if l != "}":
            continue
        for i in range(start, end):
            m = re.match(rf"  ({REG}) = insertelement (<\d+ x \S+>) poison, (.* i(?:32|64) 0)$", lines[i])
            if not m:
                continue
            r, ty, rest = m.groups()
            pat = re.compile(re.escape(r) + r"(?![-$._A-Za-z0-9\"])")
            uses = [j for j in range(start, end) if j != i and pat.search(lines[j])]
            shuf = re.compile(
                rf"  {REG} = shufflevector {re.escape(ty)} {re.escape(r)}, {re.escape(ty)} poison, <\d+ x i32> zeroinitializer$"
            )
            if uses and all(shuf.match(lines[j]) for j in uses):
                lines[i] = f"  {r} = insertelement {ty} zeroinitializer, {rest}"
                for j in uses:
                    lines[j] = lines[j].replace(f"{ty} poison", f"{ty} zeroinitializer")
    return "\n".join(lines) + "\n"


def type_size(ty, types):
    """Bytes of an array element, for the plain types a core uses. None when unsure."""
    if m := re.fullmatch(r"i(8|16|32|64)", ty):
        return int(m.group(1)) // 8
    if m := re.fullmatch(r"<\{ (%\S+|i\d+) \}>", types.get(ty, "")):
        return type_size(m.group(1), types)
    return None


def offsets(text):
    """LLVM may compute `p - 4` once and add `4 * i` in a loop. Without `inbounds` that is defined
    even when `p - 4` is outside the object, but SAW refuses the intermediate pointer. When it is
    used only for a second such step, add the offsets first: the same address by the same
    arithmetic. The address that is finally used is still checked."""
    types = dict(re.findall(r"^(%\S+) = type (.*)$", text, re.M))
    w = "i32" if re.search(r"^target datalayout = .*-p:32:", text, re.M) else "i64"
    lines, start = text.splitlines(), 0
    for end, l in enumerate(lines):
        if l.startswith("define "):
            start = end
        if l != "}":
            continue
        for i in range(start, end):
            m = re.match(rf"  ({REG}) = getelementptr i8, ptr ({REG}), {w} (-\d+)$", lines[i])
            if not m:
                continue
            r, base, off = m.groups()
            pat = re.compile(re.escape(r) + r"(?![-$._A-Za-z0-9\"])")
            uses = [j for j in range(start, end) if j != i and pat.search(lines[j])]
            steps = [re.match(rf"  ({REG}) = getelementptr (\S+), ptr {re.escape(r)}, {w} ({REG}|\d+)$", lines[j]) for j in uses]
            if not uses or not all(s and type_size(s.group(2), types) for s in steps):
                continue
            for j, s in zip(uses, steps, strict=True):
                t = f"%sound.o{j}"
                lines[j] = (
                    f"  {t}.m = mul {w} {s.group(3)}, {type_size(s.group(2), types)}\n  {t} = add {w} {t}.m, {off}\n  {s.group(1)} = getelementptr i8, ptr {base}, {w} {t}"
                )
            lines[i] = f"  ; {r}: folded into its uses"
    return "\n".join(lines) + "\n"


# SAW cannot parse the data layout of the 32-bit Arm and RISC-V targets, and clang always writes a
# target's own. Their copies are labelled as wasm32, whose layout says the same about everything a
# proof uses. What it does not say the same about is the stack, vectors and function pointers.
WASM = (
    'target datalayout = "e-m:e-p:32:32-p10:8:8-p20:8:8-i64:64-i128:128-n32:64-S128-ni:1:10:20"\ntarget triple = "wasm32-unknown-none-wasm"'
)


def relabel(text):
    m = re.search(r'^target datalayout = "([^"]*)"\ntarget triple = "(thumb|armv|riscv32)[^"]*"', text, re.M)
    if not m:
        return text
    if other := set(m.group(1).split("-")) - {"e", "m:e", "p:32:32", "i64:64", "a:0:32", "n32", "S64", "S128", "Fi8", "v128:64:128"}:
        raise Fail(f"unreviewed data layout: {', '.join(sorted(other))}")
    if re.search(r"^%.* = type .*<\d+ x ", text, re.M):
        raise Fail("a struct holds a vector, whose alignment differs on this target")
    return text.replace(m.group(0), WASM)


def arguments(line, at):
    """-> (the comma-separated items of the parenthesis that opens at `at`, the position after it)"""
    items, depth, quoted, start = [], 0, False, at + 1
    for i in range(at, len(line)):
        ch = line[i]
        if ch == '"':
            quoted = not quoted
        if quoted:
            continue
        depth += (ch in "([{<") - (ch in ")]}>")
        if depth == 0 or (ch == "," and depth == 1):
            items.append(line[start:i])
            start = i + 1
        if depth == 0:
            return items, i + 1
    raise Fail(f"cannot read the arguments: {line[:160]}")


def unused_poison(text):
    """LLVM passes poison for a parameter that the called function never mentions. SAW refuses to pass
    poison, so zero goes there only for an unused scalar with reviewed attributes. A call can itself require a
    defined argument (notably noundef on either side), even if the callee never reads it."""
    unused = {}
    for n, body in Module(text).funcs.items():
        head, _, rest = body.partition("\n")
        ps, _ = arguments(head, head.index(n + "(") + len(n))
        used = set(re.findall(REG, rest))
        unused[n] = {i: p.strip() for i, p in enumerate(ps) if (r := re.search(rf"({REG})$", p.strip())) and r[1] not in used}
    out = []
    for l in text.splitlines():
        if re.search(r"\bcall\b.* (poison|undef)\b", l) and (c := re.search(NAME + r"(?=\()", l)) and unused.get(c[0]):
            items, end = arguments(l, c.end())
            for i, formal in unused[c[0]].items():
                if i >= len(items) or not re.search(r" (poison|undef)$", items[i]):
                    continue
                # Only rewrite a bare integer or pointer on both sides. Attributes such as
                # dereferenceable can imply noundef, so a blacklist is insufficient.
                # Typed throws also emits a dummy swiftself pointer, with no definedness constraint.
                attrs = r"(?:(?:swiftself|readnone|captures\(none\)) )*"
                plain = re.fullmatch(rf"(i\d+|ptr) {attrs}{REG}", formal)
                if not plain or not re.fullmatch(rf"{plain[1]} {attrs}(poison|undef)", items[i].strip()):
                    raise Fail(f"cannot erase poison or undef for {c[0]} argument {i}: expected a plain scalar on both sides")
                items[i] = re.sub(r" (poison|undef)$", " zeroinitializer", items[i])
            l = l[: c.end()] + "(" + ",".join(items) + ")" + l[end:]
        out.append(l)
    return "\n".join(out) + "\n"


def single_threaded(text):
    """Atomic operations as plain ones, and `ptr > null`, which Swift asks of an object's address, as
    `ptr != null`. Right only when one thread runs the code: that is what `heap = true` assumes."""
    text = re.sub(rf"load atomic (i\d+), ptr ({ADDR}) \w+, ", r"load \1, ptr \2, ", text)
    text = re.sub(rf"store atomic (i\d+ \S+), ptr ({ADDR}) \w+, ", r"store \1, ptr \2, ", text)
    text = "\n".join(l.replace(" global ", " constant ", 1) if l.split(" = ")[0] in HEAP_STATE else l for l in text.splitlines()) + "\n"
    k = 0

    def rmw(m):
        nonlocal k
        k += 1
        r, op, p, t, v, a = m.groups()
        return f"  {r} = load {t}, ptr {p}, align {a}\n  %sound.rmw{k} = {op} {t} {r}, {v}\n  store {t} %sound.rmw{k}, ptr {p}, align {a}"

    text = re.sub(rf"^  ({REG}) = atomicrmw (add|sub) ptr ({ADDR}), (i\d+) (\d+) \w+, align (\d+)", rmw, text, flags=re.M)
    return re.sub(rf"icmp sgt ptr ({REG}), null", r"icmp ne ptr \1, null", text)


def unused_phi_poison(text):
    """LLVM writes `poison` for the value of a variable on a path that does not use it, and SAW cannot run
    that. Here the value is zero, beside a flag that says it is poison. The flag follows the value from one
    phi to the next, and every other instruction that uses it first divides by zero if it is set."""
    phi = re.compile(rf"^  ({REG}) = phi (i\d+|ptr) (\[.*\])(?:, !.*)?$")
    k, res = 0, []
    for body in re.split(r"(?m)^(?=define )", text):
        lines = body.splitlines()
        phis = {m[1]: (m[2], re.findall(r"\[ (\S+), (\S+) \]", m[3])) for l in lines if (m := phi.match(l))}
        flag: dict[str, Any] = {r: None for r, (_, vs) in phis.items() if any(v == "poison" for v, _ in vs)}
        while more := [r for r, (_, vs) in phis.items() if r not in flag and any(v in flag for v, _ in vs)]:
            flag |= dict.fromkeys(more)
        for r in flag:
            k += 1
            flag[r] = f"%sound.phi{k}"
        for l in lines if flag else []:
            m = phi.match(l)
            if m and m[1] in flag:
                zero = "null" if m[2] == "ptr" else "0"
                res.append(re.sub(r"\[ poison, ", f"[ {zero}, ", l))
                res.append(
                    f"  {flag[m[1]]} = phi i1 "
                    + ", ".join(f"[ {'true' if v == 'poison' else flag.get(v, 'false')}, {b} ]" for v, b in phis[m[1]][1])
                )
                continue
            if not m:
                for r in sorted(set(re.findall(REG, l.split(" = ", 1)[-1])) & set(flag)):
                    k += 1
                    res += [f"  %sound.use{k}a = select i1 {flag[r]}, i8 0, i8 1", f"  %sound.use{k} = udiv i8 1, %sound.use{k}a"]
            res.append(l)
        if not flag:
            res += lines
    return "\n".join(res) + "\n"


def named_release(text):
    """swift_release calls the function that frees an object through its class. SAW needs to know which it
    is, and does not after a write to a place that depends on the input. The classes in the module say
    what it can be. In SAW's copy they hold a number for each such function, and swift_release calls the
    function with that number by name. The indirect call stays, and is refused, for anything else."""
    table = lambda l: re.match(NAME + r" = .* constant ", l) and re.match(NAME, l)[0].endswith('Mf"')
    frees = sorted({n for l in text.splitlines() if table(l) for n in Module.refs(l) if "CfD" in n})
    word = "i32" if re.search(r"^target datalayout = .*-p:32:", text, re.M) else "i64"
    tag = {n: f"inttoptr ({word} {i + 1} to ptr)" for i, n in enumerate(frees)}
    text = (
        "\n".join(re.sub(r"ptr (" + NAME + r")", lambda m: "ptr " + tag.get(m[1], m[1]), l) if table(l) else l for l in text.splitlines())
        + "\n"
    )
    k = 0

    def by_name(m):
        nonlocal k
        k += 1
        line, conv, f, args, done = m.groups()
        if bad := [
            n
            for n in frees
            if not re.search(rf"(?m)^define [^@\n]*{re.escape(n)}\(", text)
            or bool(conv) != bool(re.search(rf"(?m)^define [^@\n]*\bswiftcc [^@\n]*{re.escape(n)}\(", text))
        ]:
            raise Fail(f"swift_release and {bad[0]} do not have the same calling convention")
        L = []
        for i, n in enumerate(frees):
            L += [
                f"  %sound.f{k}.{i} = icmp eq ptr {f}, {tag[n]}",
                f"  br i1 %sound.f{k}.{i}, label %sound.c{k}.{i}, label %sound.n{k}.{i}",
                f"sound.c{k}.{i}:",
                f"  call {conv or ''}void {n}({args})",
                f"  br label {done}",
                f"sound.n{k}.{i}:",
            ]
        return "\n".join([*L, line, f"  br label {done}"])

    out = []
    for body in re.split(r"(?m)^(?=define )", text):
        # Only where nothing else happens between the call and the end of the function
        if re.match(r"define .*@(?:swift_release|\"sound\.h\.swift_release)", body) and (
            end := re.search(r"(?m)^(\d+):[^\n]*\n  ret void$", body)
        ):
            body = re.sub(
                rf"(?m)^(  (?:tail )?call (swiftcc )?void ({REG})\((ptr [^\n]*?)\)(?: #\d+)?)\n  br label (%{end[1]})$", by_name, body
            )
        out.append(body)
    return "".join(out)


def pointer_order(text):
    """Orderings of pointers, for a proof with SAW's lax pointer ordering. LLVM defines `p < q` for two
    allocations, and either answer is possible. SAW's lax ordering always answers that the older one is
    lower. So it may decide nothing: each ordering gets an obligation that rules that out.
      - (x1 < y1) or (x2 >= y2), and its negation (x1 >= y1) and (x2 < y2): "x is outside y's range", which a
        move asks. When x1, x2 are in one allocation and y1, y2 in one, two allocations give the same
        answer in every order. The obligations are x1 ~ x2 and y1 ~ y2.
      - any other: x ~ y, the two are in one allocation.
    `a ~ b` is a subtraction, which SAW refuses for two allocations."""
    word = "i32" if re.search(r"^target datalayout = .*-p:32:", text, re.M) else "i64"
    cmp = re.compile(rf"^  ({REG}) = icmp (?:samesign )?(\w+) ptr (\S+), (\S+?)(?:, !.*)?$")
    both = re.compile(
        rf"^  {REG} = (?:select i1 ({REG}), i1 (?:true, i1 ({REG})|({REG}), i1 false)|(or|and) (?:disjoint )?i1 ({REG}), ({REG}))(?:, !.*)?$"
    )
    k, res = 0, []

    def same(a, b):
        nonlocal k
        k += 1
        return [
            f"  %sound.o{k}a = ptrtoint ptr {a} to {word}",
            f"  %sound.o{k}b = ptrtoint ptr {b} to {word}",
            f"  %sound.o{k} = sub {word} %sound.o{k}a, %sound.o{k}b",
        ]

    for body in re.split(r"(?m)^(?=define )", text):
        lines = body.splitlines()
        orders = {m[1]: m.groups()[1:] for l in lines if (m := cmp.match(l)) and m[2] not in ("eq", "ne")}
        if bad := [o for o in orders.values() if o[0][0] == "s"]:
            raise Fail(f"signed comparison of pointers: {bad[0]}")
        uses = {r: sum(r in re.findall(REG, l) for l in lines) - 1 for r in orders}
        paired, before = set(), {}
        for i, l in enumerate(lines):
            if not (m := both.match(l)):
                continue
            a, b = (m[5], m[6]) if m[4] else (m[1], m[2] or m[3])
            want = {"ult", "uge"} if a in orders and b in orders else None
            if not want or {orders[a][0], orders[b][0]} != want or uses[a] != 1 or uses[b] != 1:
                continue
            low, high = (a, b) if (orders[a][0] == "ult") == bool(m[2] or m[4] == "or") else (b, a)
            # Outside: low is x1 < y1 and high is x2 >= y2. Inside: low is x1 >= y1 and high is x2 < y2.
            paired |= {a, b}
            before[i] = same(orders[low][1], orders[high][1]) + same(orders[low][2], orders[high][2])
        for i, l in enumerate(lines):
            res += before.get(i, [])
            if (m := cmp.match(l)) and m[1] in orders and m[1] not in paired:
                res += same(m[3], m[4])
            res.append(l)
    return "\n".join(res) + "\n"


def legalize(text):
    """Rewrites for SAW 1.6 gaps, in the copy SAW reads (tasks_corres compares the original).
    - poison lanes under a broadcast: see splats(). Pointers outside an object: see offsets().
    - llvm.*.sat has no semantics there: spelled out with the overflow intrinsics.
    - `load i1` panics: read the byte instead. A byte other than 0 or 1 makes that load undefined,
      so the rewrite divides by (byte <= 1), which SAW refuses unless it is always true."""
    text = offsets(splats(unused_poison(relabel(text))))
    out, sats, decl = [], set(), set()
    for i, l in enumerate(text.splitlines()):
        if m := re.match(rf"  ({REG}) = load i1, ptr ({REG}),? ?(align \d+)?", l):
            n = f"%sound.b{i}"
            out += [
                f"  {n} = load i8, ptr {m.group(2)}, {m.group(3) or 'align 1'}",
                f"  {n}.k = icmp ule i8 {n}, 1",
                f"  {n}.z = zext i1 {n}.k to i8",
                f"  {n}.d = udiv i8 {n}, {n}.z",
                f"  {m.group(1)} = trunc i8 {n}.d to i1",
            ]
        elif m := re.match(rf"  store i1 (\S+), ptr ({REG}),? ?(align \d+)?", l):
            out += [f"  %sound.b{i} = zext i1 {m.group(1)} to i8", f"  store i8 %sound.b{i}, ptr {m.group(2)}, {m.group(3) or 'align 1'}"]
        elif l.startswith("declare ") and ".sat.i" in l:
            continue
        else:
            for m in re.finditer(r"@llvm\.([us])(add|sub)\.sat\.i(\d+)", l):
                sats.add(m.groups())
            out.append(re.sub(r"@llvm\.([us](?:add|sub)\.sat\.i\d+)", r"@sound.\1", l))
    for sg, op, w in sorted(sats):
        f = f"@llvm.{sg}{op}.with.overflow.i{w}"
        lim = {"uadd": "-1", "usub": "0"}.get(sg + op, "%lim")
        out += [
            f"define i{w} @sound.{sg}{op}.sat.i{w}(i{w} %a, i{w} %b) {{",
            f"  %p = call {{ i{w}, i1 }} {f}(i{w} %a, i{w} %b)",
            f"  %v = extractvalue {{ i{w}, i1 }} %p, 0",
            f"  %o = extractvalue {{ i{w}, i1 }} %p, 1",
            f"  %n = icmp slt i{w} %a, 0",
            f"  %lim = select i1 %n, i{w} {-(1 << (int(w) - 1))}, i{w} {(1 << (int(w) - 1)) - 1}",
            f"  %r = select i1 %o, i{w} {lim}, i{w} %v",
            f"  ret i{w} %r",
            "}",
        ]
        if not re.search(rf"^declare .*{re.escape(f)}\(", text, re.M):
            decl.add(f"declare {{ i{w}, i1 }} {f}(i{w}, i{w})")
    return "\n".join(out + sorted(decl)) + "\n"


def assemble(ll, bc):
    if (text := Path(ll).read_text()) != unnamed(text):
        raise Fail(f"assemble: {Path(ll).name} has functions without a name, which SAW takes for one another")
    # -emit-bc is not used: Swift 6.4.4 crashes in BitcodeWriterPass for optimized Embedded.
    rc, log = run([*ir_clang(ll), "-emit-llvm", ll, "-o", bc])
    if rc:
        raise Fail("assemble: " + log[-300:])
    return bc


def plain_attrs(define):
    """A define line without parenthesized attributes, whose commas would split parameters."""
    return re.sub(r"\b(range|initializes|captures|dereferenceable|sret|memory)\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)", "", define)


def ll_sig(line):
    """(return type, parameter types, has sret) of a define or declare line."""
    m = re.search(r"^(?:define|declare) .*?(void|i\d+|ptr|\{[^}]*\}|\[[^\]]*\]) (" + NAME + r")\((.*?)\)", plain_attrs(line))
    if not m:
        raise Fail(f"cannot read the signature: {line[:160]}")
    return m.group(1), [p.split()[0] for p in m.group(3).split(",") if p.strip()], "sret(" in line
