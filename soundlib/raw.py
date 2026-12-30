"""Contracts on an LLVM signature, written by hand. sound's own tests use them to check how it
reads IR; Swift contracts are written on Swift types."""

import re

from .common import Fail


def parse_ty(t):
    m = re.fullmatch(r"(?:\[(\d+)\])?(?:\[(\d+)\])?i(\d+)", t)
    if not m:
        raise Fail(f"contract: bad type {t}")
    return [int(x) for x in m.groups()[:2] if x], int(m.group(3))


def saw_ty(t):
    dims, w = parse_ty(t)
    s = f"(llvm_int {w})"
    for d in reversed(dims):
        s = f"(llvm_array {d} {s})"
    return s


def cry_ty(t):
    dims, w = parse_ty(t)
    return "".join(f"[{d}]" for d in dims) + f"[{w}]"


def parse_param(p):
    """'x:i64' | 'p:*{a:i32,_:i32,b:[4]i64}' (readonly) | 'r:^{..}' (sret out) -> (kind, name, fields)"""
    name, ty = p.split(":", 1)
    if ty[0] in "*^":
        fields = [f.split(":") for f in ty[2:-1].split(",")]
        return ("in" if ty[0] == "*" else "out"), name, fields
    return "scalar", name, [(name, ty)]


def saw_script(unit, c, bc, vacuity=True, poison=()):
    ps = [parse_param(p) for p in c.get("params", [])]
    L = ["enable_experimental;", f'import "{unit["dir"] / unit["spec"]}";', f'm <- llvm_load_module "{bc}";', "let contract = do {"]
    args, ins, late = [], [], []
    outs = []
    for kind, name, fields in ps:
        if kind == "scalar":
            L.append(f'  {name} <- llvm_fresh_var "{name}" {saw_ty(fields[0][1])};')
            args.append(f"llvm_term {name}")
            ins.append((name, fields[0][1]))
            continue
        st = "(llvm_struct_type [" + ", ".join(saw_ty(t) for _, t in fields) + "])"
        alloc = "llvm_alloc_readonly_aligned" if kind == "in" else "llvm_alloc_aligned"
        L.append(f"  {name}_p <- {alloc} {c.get('align', 8)} {st};")
        args.append(f"{name}_p")
        for i, (f, t) in enumerate(fields):
            if f == "_":
                continue  # padding: never initialized, so reading it fails the proof
            v = f"{name}_{f}"
            bind = [f'  {v} <- llvm_fresh_var "{v}" {saw_ty(t)};', f"  llvm_points_to (llvm_elem {name}_p {i}) (llvm_term {v});"]
            if kind == "in":
                L += bind
                ins.append((v, t))
            else:
                late += bind
                outs.append(v)
    names = " ".join(n for n, _ in ins)
    if c.get("pre"):
        L.append(f"  llvm_precond {{{{ {c['pre']} {names} }}}};")
    L.append(f"  llvm_execute_func [{', '.join(args)}];")
    ret = c.get("ret", "void")
    if ret.startswith("{"):
        fs = [f.split(":") for f in ret[1:-1].split(",")]
        for f, t in fs:
            L.append(f'  ret_{f} <- llvm_fresh_var "ret_{f}" {saw_ty(t)};')
            outs.append(f"ret_{f}")
        L.append("  llvm_return (llvm_struct_value [" + ", ".join(f"llvm_term ret_{f}" for f, _ in fs) + "]);")
    elif ret != "void":
        L.append(f'  ret <- llvm_fresh_var "ret" {saw_ty(ret)};')
        outs.append("ret")
        L.append("  llvm_return (llvm_term ret);")
    L += late
    L.append(f"  llvm_postcond {{{{ {c['post']} {names} {' '.join(outs)} }}}};")
    L.append("};")
    solver = c.get("solver", "z3")
    if vacuity and c.get("pre"):
        sig = " ".join(f"({n} : {cry_ty(t)})" for n, t in ins)
        L.append(f"r <- sat z3 {{{{ \\{sig} -> {c['pre']} {names} }}}};")
        L.append('caseSatResult r (fail "VACUOUS precondition") (\\_ -> print "SOUND-NONVACUOUS");')
    for w in poison:
        L.append(
            f'p{w} <- llvm_unsafe_assume_spec m "sound_poison_i{w}" do {{ llvm_execute_func []; v <- llvm_fresh_var "poison" (llvm_int {w}); llvm_return (llvm_term v); }};'
        )
    L.append(f'llvm_verify m "{c["symbol"]}" [{", ".join(f"p{w}" for w in poison)}] true contract {solver};')
    L.append('print "SOUND-PROVED";')
    return "\n".join(L) + "\n"
