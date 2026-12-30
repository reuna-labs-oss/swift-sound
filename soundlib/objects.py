"""Comparing machine code: the object swiftc ships against the one the proved IR generates."""

import re
from pathlib import Path

from .common import SWIFT_BIN, Fail, run

LOADS = tuple(f"R_AARCH64_LDST{n}_ABS_LO12_NC" for n in (8, 16, 32, 64, 128))


def func_bytes(obj, syms):
    """Normalized disassembly with relocations, per symbol. Two names are resolved: a Mach-O
    temporary label at a function's own start, and an outlined fragment, which the machine
    outliner numbers per module and which is replaced by its body."""
    rc, log = run([SWIFT_BIN / "llvm-objdump", "-d", "-r", "--no-show-raw-insn", "--no-leading-addr", "--show-all-symbols", obj])
    if rc:
        raise Fail("objdump: " + log[-300:])
    out, names, body = {}, [], None
    for l in log.splitlines():
        m = re.match(r"^<(.+)>:$", l)
        if m:
            if body:  # a label after instructions starts a new function
                names = []
            names.append(m.group(1))
            body = []
            for n in names:
                out[n] = (body, names)
        elif body is not None and l.startswith((" ", "\t")) and l.strip():
            body.append(l)

    tables = []  # read-only data the code refers to, in order of appearance

    def norm(sym, depth=0):
        if sym not in out:
            return None
        if depth > 4:
            raise Fail(f"{sym}: outlined fragments nested too deeply")
        lines, alias = out[sym]
        res, start = [], []  # start[i]: where original instruction i begins in res
        for l in lines:
            if not re.match(r"\s*(?:[0-9a-f]+: +)?(?:R_|ARM64_RELOC)", l):
                start.append(len(res))
            l = re.sub(r"\s+", " ", re.split(r"\s+(?:;|//) =", l)[0]).strip()
            for n in alias:
                l = re.sub(rf"0x[0-9a-f]+ <{re.escape(n)}(\+0x[0-9a-f]+)?>", r"<self\1>", l)
            l = re.sub(r"0x[0-9a-f]+ (<_?OUTLINED_FUNCTION_\d+>)", r"\1", l)
            # A merged function has no symbol. It is part of the body before it, and compared with that.
            if (o := re.search(r"0x[0-9a-f]+ <([^+>]+)(\+0x[0-9a-f]+)>$", l)) and o.group(1) in syms:
                l = f"{l[: o.start()]}<{o.group(1)}{o.group(2)}>"
            m = re.search(r"_?OUTLINED_FUNCTION_\d+", l)
            if m and not re.match(r"^[0-9a-f]+: R_|^ARM64_RELOC|^R_AARCH64", l) and re.match(r"^bl? ", l):
                frag = norm(m.group(0), depth + 1)
                if not frag:
                    raise Fail(f"{sym}: cannot resolve {l}")
                # `b` tail-jumps to a fragment that returns; `bl` calls one and comes back.
                if l.startswith("bl ") and frag[-1] == "ret":
                    frag = frag[:-1]
                elif l.startswith("bl ") and frag[-2:-1] == ["b"] and frag[-1].startswith("-> "):
                    frag = frag[:-2] + ["bl", frag[-1]]  # the fragment ends by tail-calling
                elif l.startswith("bl "):
                    raise Fail(f"{sym}: called fragment does not return")
                res += frag
                continue
            if m:
                continue  # the relocation naming the fragment just expanded
            r = re.match(r"^(?:[0-9a-f]+: )?((?:R_|ARM64_RELOC)\w+) (\S+)$", l)
            if not r:
                res.append(l)
            elif r.group(1) in ("R_AARCH64_CALL26", "R_AARCH64_JUMP26", "ARM64_RELOC_BRANCH26"):
                res[-1] = res[-1].split()[0]  # the printed target is a placeholder
                if r.group(2).startswith("."):  # a function without a symbol: nothing says that it is compared
                    raise Fail(f"{sym}: calls a function without a name: {l}")
                res.append("-> " + r.group(2))
            elif r.group(1) in ("R_AARCH64_ADR_PREL_PG_HI21", "R_AARCH64_ADD_ABS_LO12_NC", *LOADS) and (
                t := re.fullmatch(r"(\.rodata[.\w]*)(?:\+0x([0-9a-f]+))?", r.group(2))
            ):
                res[-1] = res[-1].rsplit(", ", 1)[0]  # likewise; the bytes are compared below
                res.append(f"-> table {t.group(1)}")
                tables.append((t.group(1), int(t.group(2) or "0", 16)))
            elif r.group(1) in ("R_AARCH64_ADR_PREL_PG_HI21", "R_AARCH64_ADD_ABS_LO12_NC", *LOADS) and (
                t := re.fullmatch(r"(\$[^+\s]+)(\+0x[0-9a-f]+)?", r.group(2))
            ):
                res[-1] = res[-1].rsplit(", ", 1)[0]  # an object with a name: a class, for one. compare() reads it.
                res.append(f"-> data {t.group(1)}{t.group(2) or ''}")
            elif r.group(1) in ("ARM64_RELOC_PAGE21", "ARM64_RELOC_PAGEOFF12"):
                res[-1] = res[-1].rsplit(", ", 1)[0]
                tables.append(macho_const(obj, r.group(2)))
                res.append(f"-> table {tables[-1][0]}")
            else:
                raise Fail(f"{sym}: relocation not handled: {l}")

        def target(m):
            off = int(m.group(1) or "0", 16)
            if off % 4 or off // 4 >= len(start):
                raise Fail(f"{sym}: branch target {m.group(0)} is not an instruction")
            return f"<line {start[off // 4]}>"

        return [re.sub(r"<self(?:\+(0x[0-9a-f]+))?>", target, l) for l in res]

    return {s: norm(s) or norm("_" + s) for s in syms}, tables


def macho_const(obj, sym):
    """A Mach-O data symbol -> (section, offset). Only read-only sections are accepted."""
    addr = re.search(rf"^([0-9a-f]+) \w {re.escape(sym)}$", run([SWIFT_BIN / "llvm-nm", "-a", obj])[1], re.M)
    if not addr:
        raise Fail(f"cannot locate {sym}")
    a, seen = int(addr.group(1), 16), set()
    for m in re.finditer(
        r"^\s*\d+ (\S+)\s+([0-9a-f]+) ([0-9a-f]+) (?:[0-9a-f]+ )?DATA", run([SWIFT_BIN / "llvm-objdump", "-h", obj])[1], re.M
    ):
        name, size, vma = m.group(1), int(m.group(2), 16), int(m.group(3), 16)
        # The first __const is __TEXT's; a later one is __DATA_CONST's.
        if vma <= a < vma + size and re.fullmatch(r"__const|__literal(4|8|16)", name) and name not in seen:
            return "__TEXT," + name, a - vma
        seen.add(name)
    raise Fail(f"{sym} is not in a read-only section")


def section(obj, name):
    f = Path(f"{obj}{name}.bin")
    rc, log = run([SWIFT_BIN / "llvm-objcopy", f"--dump-section={name}={f}", obj, "/dev/null"])
    if rc:
        raise Fail("objcopy: " + log[-300:])
    return f.read_bytes()


def named_data(obj, todo, compared):
    """{name: (its bytes, its relocations)} of data symbols, and of the data they refer to"""
    show = lambda *a: run([SWIFT_BIN / "llvm-objdump", *a, obj])[1]
    syms = {
        m[4]: (int(m[1], 16), m[2], int(m[3], 16))
        for m in re.finditer(r"(?m)^([0-9a-f]+) [^\t\n]*? (\S+)\t([0-9a-f]+) (?:\.\w+ )?(\S+)$", show("-t"))
    }
    rel = {
        n: re.findall(r"(?m)^([0-9a-f]+) (R_\w+)\s+(\S+)$", t)
        for n, t in re.findall(r"RELOCATION RECORDS FOR \[(\S+)\]:\n((?:.+\n?)*)", show("-r"))
    }
    heads = re.findall(r"(?m)^\s*\d+ (\S+)\s+[0-9a-f]+ [0-9a-f]+ ?(.*)$", show("-h"))
    res, todo = {}, list(todo)

    def place(v):
        """A function without a symbol is a place in .text: say it as an offset from the function before it"""
        m = re.fullmatch(r"(\.text[^+]*)(?:\+0x([0-9a-f]+))?", v)
        if not m:
            return v
        at = int(m[2] or "0", 16)
        near = max(((a, n) for n, (a, sec, size) in syms.items() if sec == m[1] and size and a <= at), default=(0, None))
        if near[1] not in compared:
            raise Fail(f"{v}: data refers to a function that is not compared")
        return f"{near[1]}+{at - near[0]:#x}"

    while todo:
        n = todo.pop()
        if n in res:
            continue
        if n not in syms:
            raise Fail(f"{n}: data without a symbol")
        at, sec, size = syms[n]
        if [h for h, _ in heads].count(sec) != 1 or not size:
            raise Fail(f"{n}: cannot tell what it holds")
        here = [(int(o, 16) - at, t, place(v)) for o, t, v in rel.get(sec, []) if at <= int(o, 16) < at + size]
        res[n] = (b"" if "BSS" in dict(heads)[sec] else section(obj, sec)[at : at + size], size, here)
        todo += [x for _, _, v in here if (x := v.split("+")[0]) in syms and not syms[x][1].startswith(".text") and x != n]
    return res


def compare(shipped, proved, syms):
    (a, ta), (b, tb) = func_bytes(shipped, syms), func_bytes(proved, syms)
    for s in syms:
        x, y = a[s], b[s]
        if not x or not y:
            raise Fail(f"{s}: not found in an object")
        if x != y:
            i = next((i for i, (p, q) in enumerate(zip(x, y, strict=False)) if p != q), min(len(x), len(y)) - 1)
            raise Fail(f"{s}: differs at instruction {i}: {x[i]!r} vs {y[i]!r}")
    names = {l.split()[2].split("+")[0] for v in b.values() for l in v if l.startswith("-> data ")}
    da, db = (named_data(o, names, set(syms)) if names else {} for o in (shipped, proved))
    if diff := [n for n in db if da.get(n) != db[n]]:
        raise Fail(f"{diff[0]}: this data differs")
    for (sa, oa), (sb, ob) in zip(ta, tb, strict=True):
        whole = section(proved, sb)
        if m := re.search(r"(?:\.cst|__literal)(\d+)$", sb):  # a pool of constants of one size, in any order
            end = ob + int(m.group(1))
        else:  # the proved object holds nothing but the core, so its table runs to the next one or the end
            end = min([o for x, o in tb if x == sb and o > ob] + [len(whole)])
        if section(shipped, sa)[oa : oa + end - ob] != whole[ob:end]:
            raise Fail(f"read-only table {sb}+{ob:#x} differs")
    return sum(len(v or ()) for v in a.values()), len(set(tb))
