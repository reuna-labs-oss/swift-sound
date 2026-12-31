"""What each command checks. Every task raises Fail, raises Skip, or returns what it established."""

import itertools
import re
from typing import Any

from . import dbc, objects
from .common import HOST_ARCH, LOCK, ROOT, Fail, Skip, run, workdir
from .ir import Module, gate_ir, ir_clang, unused_poison
from .swift import STRICT, Cfg, dump_ast, gate_ast, swiftc


def gate(us, sel):
    return [
        ("/".join(("gate", u.name, *s)), lambda u=u, c=c: u.gate(c))
        for u in us
        for s, c in sorted({c.source: c for c in u.configs(*sel)}.items())
    ]


def prove(us, sel):
    T = []
    for u in us:
        cs = u.configs(*sel)
        # Swift Int and conditional types can vary by target, mode and named build.
        sources = {c.source: c for c in cs}
        for l, source in itertools.product(u.lemmas, sources):

            def lem(u=u, l=l, cfg=sources[source]):
                d = workdir(u.name, "lemma", *cfg.source, l["name"])
                imp = 'import "Types.cry";\n'
                rc, log = u.saw(
                    f'import "{u.spec}";\n{imp}prove_print {l.get("solver", u.solver)} {{{{ {u.lemma_term(l, cfg)} }}}};\nprint "SOUND-PROVED";\n',
                    d / "lemma.saw",
                    cfg,
                )
                if rc or "SOUND-PROVED" not in log:
                    raise Fail(log[-600:])
                return "proved"

            T.append((f"lemma/{u.name}/{'/'.join(source)}/{l['name']}", lem))
        for cfg in cs:
            if u.dbc:
                T += contracts(u, cfg)
                continue
            for i, c in enumerate(u.contracts):

                def prv(u=u, i=i, cfg=cfg):
                    ok, how, log = u.proof(i, cfg)
                    if not ok:
                        raise Fail(u.explain(i, cfg, log))
                    return how

                T.append((f"prove/{u.name}/{cfg}/{u.cname(c)}", prv))
    return T


def contracts(u, cfg):
    """The two proofs of contracts written in Swift: of the code that ships, and of the obligations in
    the source. A function listed under [[refute]] must be refuted instead, by a reachable failure."""

    def task(name, proof, harness):
        def prv():
            ok, how, log = proof()
            if name not in u.refute:
                if not ok:
                    raise Fail(u.explain_swift(harness(), cfg, log))
                return how
            why = None if ok else dbc.reason(harness(), log)
            if not why:
                raise Fail(f"{name} should be refuted, and is not" + ("" if ok else ": " + log[-400:]))
            if u.refute[name] not in why:
                raise Fail(f"{name} is refuted, but not because of {u.refute[name]!r}: {why}")
            return "refuted: " + why

        return prv

    T = []
    for i, c in enumerate(u.contracts):
        n = c["function"]
        T.append(
            (
                f"{'refute' if n in u.refute else 'prove'}/{u.name}/{cfg}/{n}",
                task(n, lambda i=i: u.proof(i, cfg), lambda i=i: u.prep(cfg)[1][i]),
            )
        )
    # One level is enough for the source: this code never ships.
    if cfg.opt == "Osize" or u.only_level(cfg):
        for n in u.checks:
            T.append(
                (
                    f"{'refute' if n in u.refute else 'checked'}/{u.name}/{'/'.join(cfg.source)}/{n}",
                    task(n, lambda n=n: u.checked_proof(n, cfg), lambda n=n: u.checked_harness(u.front(cfg), n)),
                )
            )
    return T


def mutate(srcs, m, d):
    hits, out = 0, []
    for s in srcs:
        t = s.read_text()
        hits += t.count(m["find"])
        p = d / s.name
        changed = t.replace(m["find"], m["replace"])
        directives = lambda text: [line for line in text.splitlines() if "//@" in line]
        if directives(t) != directives(changed):
            raise Fail(f"mutant {m['name']} changes LemmaSwift directives")
        p.write_text(changed)
        out.append(p)
    if hits != 1:
        raise Fail(f"mutant {m['name']}: its pattern matches {hits} times, wanted 1")
    return out


def main_cfg(u, sel):
    """The configuration single-configuration checks use: the first selected mode, smallest code."""
    cs = u.configs(*sel)
    return next((c for c in cs if c.opt == "Osize"), cs[0]) if cs else None


def mutants(us, sel):
    T = []
    for u in us:
        cfg = main_cfg(u, sel)
        for m in u.mutants if cfg else []:

            def mut(u=u, m=m, cfg=cfg):
                d = workdir(u.name, "mutant", m["name"])
                if u.dbc:
                    if not (why := u.mutant_refuted(m, mutate(u.srcs, m, d), cfg, d)):
                        raise Fail("SURVIVED: the contract does not notice this change")
                    return "refuted: " + why
                i = next(i for i, c in enumerate(u.contracts) if u.cname(c) == m["kills"])
                srcs = mutate(u.srcs, m, d)
                # A kill means nothing if the unmodified code does not prove the same way.
                if not u.proof(i, cfg)[0]:
                    raise Fail("the unmodified code does not prove, so this says nothing")
                ok, _, log = u.verify(i, cfg, u.build(srcs, cfg, d), d, vacuity=False)
                if ok:
                    raise Fail("SURVIVED: the contract does not notice this change")
                # A crash or a type error is not a kill: demand a counterexample.
                if "Proof failed" not in log or "Counterexample" not in log:
                    raise Fail("not refuted by a counterexample: " + log[-400:])
                return "refuted"

            T.append((f"mutant/{u.name}/{m['name']}", mut))
    return T


def codegen(flags):
    """clang's spelling of the swiftc flags that change code generation"""
    out = []
    for f, x in itertools.pairwise(flags):
        out += ["-mllvm", x] if f == "-Xllvm" else [x] if f == "-Xcc" and x.startswith(("-m", "-f")) else []
    return out


def corres(us, sel):
    """The code swiftc emits for a proved function is the code the proved slice generates."""
    T = []
    for u in us:
        for cfg in u.configs(*sel) if u.contracts else []:

            def cor(u=u, cfg=cfg, control=(cfg == main_cfg(u, sel))):
                if cfg.arch != "arm64":
                    raise Skip("object comparison reads arm64 only")
                b = u.built(cfg)
                d = workdir(u.name, "corres", *cfg.parts)
                swiftc(u.srcs, cfg, "-c", d / "swift.o", u.fl(cfg), u.module)
                rc, log = run(
                    [
                        *ir_clang(b.slice),
                        *codegen(u.fl(cfg)),
                        "-" + {"O": "O2", "Osize": "Os"}[cfg.opt],
                        "-Xclang",
                        "-disable-llvm-passes",
                        b.slice,
                        "-o",
                        d / "slice.o",
                    ]
                )
                if rc:
                    raise Fail("codegen: " + log[-300:])
                syms = [n[1:].strip('"') for n in b.funcs if not n.startswith("@sound.unnamed.")]  # see objects.compare()
                # A function may be declared uncompared, with a reason. Then this is not a pass.
                odd = {}
                for c, h in zip(u.contracts, u.prep(cfg)[1], strict=True):
                    if c.get("uncompared"):
                        try:
                            objects.compare(d / "swift.o", d / "slice.o", [h.fn.symbol])
                        except Fail:
                            odd[h.fn.symbol] = c
                syms = [s for s in syms if s not in odd]
                n, t = objects.compare(d / "swift.o", d / "slice.o", syms)
                hidden = {u.cname(c) for c in odd.values()} | set(u.inside if u.dbc else ())
                for m in (
                    [m for m in u.mutants if m["kills"] not in hidden] if control else []
                ):  # the same comparison must notice a changed program
                    swiftc(mutate(u.srcs, m, d), cfg, "-c", d / "mutant.o", u.fl(cfg), u.module)
                    try:
                        objects.compare(d / "mutant.o", d / "slice.o", syms)
                    except Fail:
                        continue
                    raise Fail(f"control: does not notice mutant {m['name']}")
                if odd:
                    raise Skip("; ".join(f"{u.name}: machine code of {u.cname(c)} not compared: {c['uncompared']}" for c in odd.values()))
                return f"{len(syms)} functions identical ({n} lines, {t} tables)"

            T.append((f"corres/{u.name}/{cfg}", cor))
    return T


def erased(us, sel):
    """The contracts leave nothing behind: without them, swiftc emits the same machine code."""
    T = []
    for u in us:
        for cfg in u.configs(*sel) if u.dbc and u.contracts else []:

            def ers(u=u, cfg=cfg):
                if cfg.arch != "arm64":
                    raise Skip("object comparison reads arm64 only")
                d = workdir(u.name, "erased", *cfg.parts)
                (d / "blank").mkdir()
                swiftc(u.srcs, cfg, "-c", d / "with.o", u.fl(cfg), u.module)
                swiftc(u.front(cfg).rewrite(d / "blank", "blank"), cfg, "-c", d / "without.o", u.fl(cfg), u.module)
                syms = [n[1:].strip('"') for n in u.built(cfg).funcs if not n.startswith("@sound.unnamed.")]  # and all they call
                n, _ = objects.compare(d / "with.o", d / "without.o", syms)
                return f"{len(syms)} functions identical ({n} lines)"

            T.append((f"erased/{u.name}/{cfg}", ers))
    return T


def deliver(us, sel):
    """A client that imports the module calls the proved symbols and holds no copy of them."""
    T = []
    for u in us:
        for cfg in u.configs(*sel) if u.contracts else []:

            def dlv(u=u, cfg=cfg):
                hs = [h for h in u.prep(cfg)[1] if h.fn.public and not (u.dbc and h.func.c)]  # a C function has C clients
                fns = [h.fn for h in hs]
                if not fns:
                    raise Skip("no public function, so nothing can import the core")
                d = workdir(u.name, "deliver", *cfg.parts)
                L = [f"import {u.module}"]
                for k, (h, f) in enumerate(zip(hs, fns, strict=True)):
                    ps = ", ".join(f"_ a{i}: {'inout ' if io else ''}{t.swift}" for i, (_, _, t, io) in enumerate(f.params))
                    args = [(l + ": " if l else "") + ("&" if io else "") + f"a{i}" for i, (l, _, _, io) in enumerate(f.params)]
                    call = f.name.split("(")[0] + f"({', '.join(args)})"
                    if u.dbc and h.func.kind == "init":
                        call = f"{u.module}.{h.func.owner}({', '.join(args)})"
                    elif u.dbc and h.slf:
                        ps = f"_ me: {'inout ' if h.slf[1] else ''}{u.module}.{h.func.owner}" + (", " + ps if ps else "")
                        call = h.func.call("me.", args)
                    elif u.dbc:
                        call = h.func.call(f"{u.module}." + (h.func.owner + "." if h.func.owner else ""), args)
                    L.append(
                        f'@_silgen_name("sound_client_{k}") public func sound_client_{k}({ps}){f" throws({f.throws.swift})" if f.throws else ""}{" -> " + f.result.swift if f.result else ""} {{ {"return " if f.result else ""}{"try " if f.throws else ""}{call} }}'
                    )
                (d / "client.swift").write_text("\n".join(L) + "\n")

                def copies(srcs):
                    swiftc(
                        srcs,
                        cfg,
                        "-c",
                        d / "core.o",
                        [*u.fl(cfg), "-emit-module", "-emit-module-path", d / f"{u.module}.swiftmodule"],
                        u.module,
                    )
                    ll = swiftc([d / "client.swift"], cfg, "-emit-ir", d / "client.ll", [*u.fl(cfg), "-I", d], "sound_client")
                    m = Module(ll.read_text())
                    names = lambda t: {n.strip('@"') for n in t}
                    return [f.name for f in fns if f.symbol not in names(m.decls) or f.symbol in names(m.funcs)]

                if cfg.mode == "embedded":  # control: without the attribute the problem must show
                    bare = []
                    for x in u.srcs:
                        y = d / x.name
                        y.write_text(x.read_text().replace("@export(interface)", ""))
                        bare.append(y)
                    if not copies(bare):
                        raise Fail("control: without @export(interface) the client should not call the core")
                if bad := copies(u.srcs):
                    raise Fail(f"an importing client does not call the proved {', '.join(bad)}")
                return f"a client calls the proved {len(fns)} functions"

            T.append((f"deliver/{u.name}/{cfg}", dlv))
    return T


# ---------------------------------------------------------------- sound's own tests
def selftest():
    T, cfg = [], Cfg("embedded", "arm64", "Osize")
    # Every program outside the subset is refused, whichever mode is selected. The file names the
    # layer that must catch it in Embedded mode.
    for f in sorted((ROOT / "tests/reject").glob("*.swift")):
        for mode in ("embedded", "standard"):

            def rej(f=f, cfg=Cfg(mode, HOST_ARCH if mode == "standard" else "arm64", "Osize")):
                d = workdir("selftest", "reject", cfg.mode, f.stem)
                want = re.search(r"^// expect: (\w+)", f.read_text(), re.M).group(1)
                why = {}

                def ir():
                    mod = Module(swiftc([f], cfg, "-emit-ir", d / "ir.ll").read_text())
                    if "@probe" not in mod.funcs:
                        raise Fail("no @probe")
                    gate_ir(mod, mod.slice(["@probe"])[1])

                for layer, fn in (
                    ("compiler", lambda: swiftc([f], cfg, "-emit-ir", d / "g.ll", STRICT)),
                    ("ast", lambda: gate_ast(dump_ast([f], cfg, d), mode=cfg.mode)),
                    ("ir", ir),
                ):
                    try:
                        fn()
                    except Fail as e:
                        why[layer] = str(e)
                if not why or (cfg.mode == "embedded" and want not in why):
                    raise Fail(f"ACCEPTED{' by ' + want if why else ''}; refused by {list(why) or 'nothing'}")
                return f"refused by {'+'.join(why)}"

            T.append((f"reject/{mode}/{f.stem}", rej))

    from .unit import Built, Unit

    # Every program with a false or misplaced contract fails, for the reason its first line gives.
    for f in sorted((ROOT / "tests/contracts").glob("*.swift")):

        def con(f=f):
            d, text, seen = workdir("selftest", "contracts", f.stem), f.read_text(), []
            want = re.match(r"// expect: (.*)", text).group(1).strip().replace("core.swift", f.name)
            (d / f.name).write_text(text)
            try:
                u = Unit(d / f.name)
                todo: list[Any] = [lambda: u.gate(cfg)] + [t for _, t in contracts(u, cfg)]
                todo.append(lambda: u.front(Cfg("standard", HOST_ARCH, "Osize")) and None)
            except Fail as e:
                seen, todo = [str(e)], []
            for t in todo:
                try:
                    t()
                except Fail as e:
                    seen.append(str(e))
            if not any(want in x for x in seen):
                raise Fail(f"wanted {want!r}, got: " + ("\n".join(x[:300] for x in seen) or "ACCEPTED"))
            return "refused: " + want

        T.append((f"contract/{f.stem}", con))

    # A model of the environment that does not fit, or that the code does not respect
    for f in sorted((ROOT / "tests/units").glob("*/sound.toml")):

        def env(f=f):
            want, seen = re.match(r"# expect: (.*)", f.read_text())[1].strip(), []
            try:
                u = Unit(f.parent, f"units-{f.parent.name}")
                todo = [lambda: u.gate(cfg)] * (want == "proved" or "subset" in want or "loop" in want) + [t for _, t in contracts(u, cfg)]
            except Fail as e:
                seen, todo = [str(e)], []
            for t in todo:
                try:
                    t()
                except Fail as e:
                    seen.append(str(e))
            if want == "proved" and not seen:
                return "proved"
            if not any(want in x for x in seen):
                raise Fail(f"wanted {want!r}, got: " + ("\n".join(x[:300] for x in seen) or "ACCEPTED"))
            return "refused: " + want

        T.append((f"unit/{f.parent.name}", env))

    # Every construct of the subset, on a 64-bit and a 32-bit target: its contracts prove, and the false
    # contract of the function called wrong is refuted.
    for f in sorted((ROOT / "tests/accept").glob("*.swift")):
        for c in (cfg, Cfg("embedded", "armv7em", "Osize")):

            def acc(f=f, c=c):
                u = Unit(f, f"accept-{c.arch}-{f.stem}")
                u.gate(c)
                bad = next(n for n in dict.fromkeys([x["function"] for x in u.contracts] + u.checks) if n.split(".")[-1] == "wrong")
                u.refute = {bad: "wrong("}
                T = contracts(u, c)
                for _, t in T:
                    t()
                return f"{len(T)} proofs"

            T.append((f"accept/{c.arch}/{f.stem}", acc))

    def lemma_widths():
        # Prepare both widths first so an accidentally shared type table cannot pass.
        d = workdir("selftest", "lemma-widths")
        (d / "core.swift").write_text("@export(interface) public func identity(_ x: UInt) -> UInt { x }\n")
        (d / "Spec.cry").write_text("module Spec where\nidentity x = x\nfits32 x = (x >> 32) == 0\n")
        (d / "sound.toml").write_text(
            '[unit]\nsources = ["core.swift"]\nspec = "Spec.cry"\n[[contract]]\nfunction = "identity"\nspec = "identity"\n'
            '[[lemma]]\nname = "width"\nprop = "fits32"\nover = ["UInt"]\n'
        )
        u = Unit(d)
        sel = (["embedded"], ["arm64", "armv7em"], ["O", "Osize"])
        cs = u.configs(*sel)
        for c in cs:
            u.prep(c)
        for c in cs:
            if f"[{c.word}]" not in u.lemma_term(u.lemmas[0], c):
                raise Fail(f"wrong lemma width for {c}")
        lemmas = [(name, check) for name, check in prove([u], sel) if name.startswith("lemma/")]
        names = sorted(name for name, _ in lemmas)
        if names != ["lemma/lemma-widths/embedded/arm64/width", "lemma/lemma-widths/embedded/armv7em/width"]:
            raise Fail(f"expected one lemma per target, got {names}")
        # Every UInt fits in 32 bits only on the 32-bit target. Require a real counterexample on arm64.
        for name, check in lemmas:
            if "/armv7em/" in name:
                check()
                continue
            try:
                check()
            except Fail as e:
                if "Invalid: [" not in str(e) or "q0 =" not in str(e):
                    raise
            else:
                raise Fail("proved that every 64-bit UInt fits in 32 bits")
        return "32-bit and 64-bit lemmas are distinct"

    T.append(("unit/lemma-widths", lemma_widths))

    # noundef on the definition or the call is a constraint even on an unused argument.
    for value, where in itertools.product(("poison", "undef"), ("definition", "call")):

        def reject_attribute(value=value, where=where):
            formal = "noundef " if where == "definition" else ""
            actual = "noundef " if where == "call" else ""
            ir = (
                f"define i8 @k(i8 {formal}%p) {{\n  ret i8 0\n}}\n"
                f"define i8 @s() {{\n  %r = call i8 @k(i8 {actual}{value})\n  ret i8 %r\n}}\n"
            )
            try:
                unused_poison(ir)
            except Fail as e:
                if "expected a plain scalar" in str(e):
                    return "refused"
                raise
            raise Fail("erased an argument that must be defined")

        T.append((f"encoding/{value}-noundef-{where}", reject_attribute))

    # The poison encoding: it must accept unused poison and refuse poison that escapes.
    head = "%c = icmp ult i8 %x, -1\n  %a = add nuw i8 %x, 1\n  "
    cases = {
        "unused-poison-accepted": ("%r = select i1 %c, i8 %a, i8 0\n  ret i8 %r", "f", True),
        "bool-byte-2-refused": (
            "%m = alloca i8, align 1\n  store i8 2, ptr %m, align 1\n  %l = load i1, ptr %m, align 1\n  %r = select i1 %l, i8 0, i8 0\n  ret i8 %r",
            "f",
            False,
        ),
        "returned-poison-refused": ("ret i8 %a", "g", False),
        "poison-stored-and-reloaded-refused": (
            "%m = alloca i8, align 1\n  store i8 %a, ptr %m, align 1\n  %l = load i8, ptr %m, align 1\n  ret i8 %l",
            "g",
            False,
        ),
        "broadcast-accepted": (
            "%v = insertelement <2 x i8> poison, i8 %x, i64 0\n  %w = shufflevector <2 x i8> %v, <2 x i8> poison, <2 x i32> zeroinitializer\n  %e = extractelement <2 x i8> %w, i64 1\n  %d = add i8 %e, 1\n  %r = select i1 %c, i8 %d, i8 0\n  ret i8 %r",
            "f",
            True,
        ),
        "poison-lane-read-refused": (
            "%v = insertelement <2 x i8> poison, i8 %x, i64 0\n  %e = extractelement <2 x i8> %v, i64 1\n  %r = and i8 %e, 0\n  ret i8 %r",
            "f",
            False,
        ),
        "offset-folded-accepted": (
            "%m = alloca [2 x i8], align 1\n  store i8 %x, ptr %m, align 1\n  %n = getelementptr inbounds i8, ptr %m, i64 1\n  store i8 %x, ptr %n, align 1\n  %q = getelementptr i8, ptr %m, i64 -1\n  %k = zext i1 %c to i64\n  %j = add i64 %k, 1\n  %s = getelementptr i8, ptr %q, i64 %j\n  %e = load i8, ptr %s, align 1\n  %d = add i8 %e, 1\n  %r = select i1 %c, i8 %d, i8 0\n  ret i8 %r",
            "f",
            True,
        ),
        "access-before-object-refused": (
            "%m = alloca [2 x i8], align 1\n  store i8 %x, ptr %m, align 1\n  %n = getelementptr inbounds i8, ptr %m, i64 1\n  store i8 %x, ptr %n, align 1\n  %q = getelementptr i8, ptr %m, i64 -1\n  %k = zext i1 %c to i64\n  %j = add i64 %k, 0\n  %s = getelementptr i8, ptr %q, i64 %j\n  %e = load i8, ptr %s, align 1\n  %d = add i8 %e, 1\n  %r = select i1 %c, i8 %d, i8 0\n  ret i8 %r",
            "f",
            False,
        ),
        "unused-far-shift-accepted": (
            "%q = shl i8 1, %x\n  %k = icmp ult i8 %x, 8\n  %y = select i1 %k, i8 %q, i8 0\n  %z = and i8 %y, 0\n  %d = select i1 %c, i8 %a, i8 0\n  %r = or i8 %d, %z\n  ret i8 %r",
            "f",
            True,
        ),
        "returned-far-shift-refused": ("%q = lshr i8 %x, %x\n  %r = or i8 %q, 0\n  ret i8 %r", "h", False),
        "lossy-exact-shift-refused": ("%q = lshr exact i8 %x, 1\n  ret i8 %q", "h", False),
        "unused-poison-argument-accepted": (
            "%u = call i8 @k(i8 poison, i8 %x)\n  %d = add i8 %u, 1\n  %r = select i1 %c, i8 %d, i8 0\n  ret i8 %r\n}\ndefine internal i8 @k(i8 %p, i8 %q) {\n  ret i8 %q",
            "f",
            True,
        ),
        "used-poison-argument-refused": (
            "%u = call i8 @k(i8 poison, i8 %x)\n  %d = add i8 %u, 1\n  %r = select i1 %c, i8 %d, i8 0\n  ret i8 %r\n}\ndefine internal i8 @k(i8 %p, i8 %q) {\n  %z = and i8 %p, 0\n  %w = or i8 %z, %q\n  ret i8 %w",
            "f",
            False,
        ),
        "branch-on-poison-refused": (
            "%b = icmp eq i8 %a, 7\n  br i1 %b, label %t, label %e\nt:\n  br label %e\ne:\n  %r = select i1 %c, i8 %a, i8 0\n  ret i8 %r",
            "f",
            False,
        ),
    }

    # A value-only postcondition can hold for every replacement even when
    # returning the original value is undefined. The exit guard must catch it.
    def merge(left, right):
        return (
            "br i1 %c, label %yes, label %no\nyes:\n  br label %join\nno:\n  br label %join\njoin:\n"
            f"  %v = phi i8 [ {left}, %yes ], [ {right}, %no ]\n  %r = and i8 %v, 0\n  ret i8 %r"
        )

    def loop(incoming):
        return (
            "br label %again\nagain:\n  %i = phi i8 [ 0, %entry ], [ %next, %again ]\n"
            f"  %carry = phi i8 [ 0, %entry ], [ {incoming}, %again ]\n"
            "  %next = add i8 %i, 1\n  %first = icmp eq i8 %i, 0\n"
            "  br i1 %first, label %again, label %done\ndone:\n  %r = and i8 %carry, 0\n  ret i8 %r"
        )

    guarded = {
        "masked-return": ("%r = and i8 %a, 0\n  ret i8 %r", False),
        "masked-far-shift": ("%q = shl i8 1, %x\n  %r = xor i8 %q, %q\n  ret i8 %r", False),
        "masked-chain": ("%q = add nuw i8 %a, 0\n  %r = and i8 %q, 0\n  ret i8 %r", False),
        "masked-two-sources": ("%q = sub nuw i8 %x, 1\n  %v = or i8 %a, %q\n  %r = and i8 %v, 0\n  ret i8 %r", False),
        "masked-select": ("%v = select i1 %c, i8 0, i8 %a\n  %r = and i8 %v, 0\n  ret i8 %r", False),
        "masked-phi": (merge("0", "%a"), False),
        "discarded-phi": (merge("%a", "0"), True),
        "carried-loop": (loop("%a"), False),
        "discarded-loop": ("%safe = select i1 %c, i8 %a, i8 0\n  " + loop("%safe"), True),
    }
    cases |= {n: (body, "isZeroResult", want) for n, (body, want) in guarded.items()}

    # Two allocations have no fixed order. Only a question with one answer in every order may be asked.
    two = "%p = alloca [4 x i8], align 8\n  %q = alloca [4 x i8], align 8\n  %p1 = getelementptr inbounds i8, ptr %p, i64 4\n  %q1 = getelementptr inbounds i8, ptr %q, i64 4\n  "
    use = "\n  %m = select i1 %o, i8 %a, i8 1\n  %r = select i1 %c, i8 %m, i8 0\n  ret i8 %r"
    heap = {
        "order-outside-accepted": (
            two + "%u = icmp ult ptr %q, %p\n  %v = icmp uge ptr %q, %p1\n  %o = select i1 %u, i1 true, i1 %v" + use,
            "f",
            True,
        ),
        "order-inside-accepted": (
            two + "%u = icmp uge ptr %p, %q\n  %v = icmp ult ptr %p, %q1\n  %w = and i1 %u, %v\n  %o = xor i1 %w, true" + use,
            "f",
            True,
        ),
        "order-one-allocation-accepted": (two + "%o = icmp ult ptr %q, %q1" + use, "f", True),
        "order-of-two-refused": (two + "%o = icmp ult ptr %p, %q" + use, "f", False),
        "order-of-two-reversed-refused": (two + "%v = icmp ult ptr %q, %p\n  %o = xor i1 %v, true" + use, "f", False),
        "order-mixed-pair-refused": (
            two + "%u = icmp ult ptr %p, %q\n  %v = icmp uge ptr %q, %p1\n  %o = select i1 %u, i1 true, i1 %v" + use,
            "f",
            False,
        ),
        "order-used-twice-refused": (
            two + "%u = icmp ult ptr %p, %q\n  %v = icmp uge ptr %p, %q1\n  %w = select i1 %u, i1 true, i1 %v\n  %o = and i1 %w, %u" + use,
            "f",
            False,
        ),
    }

    # `poison` on a path that does not use the value, then on one that does; also through a second phi
    def path(use):
        return (
            "%w = add i8 %x, 0\n  br i1 %c, label %one, label %two\none:\n  br label %both\ntwo:\n  br label %both\nboth:\n  %v = phi i8 [ poison, %one ], [ %w, %two ]\n"
            f"  br i1 %c, label %no, label %yes\nyes:\n  br label %end\nno:\n  br label %end\nend:\n  %z = phi i8 [ %v, %yes ], [ {use}, %no ]\n  ret i8 %z"
        )

    cases |= {"phi-poison-unused-accepted": (path("%w"), "p", True), "phi-poison-used-refused": (path("%v"), "p", False)}
    # Two functions without a name and with one type: each call has to reach its own.
    pair = "define private i8 @0(i8 %x) {\n  %r = add i8 %x, 1\n  ret i8 %r\n}\ndefine private i8 @1(i8 %x) {\n  ret i8 %x\n}\n"
    names = {
        "unnamed-first-accepted": ("%r = call i8 @0(i8 %x)\n  ret i8 %r", "f", True),
        "unnamed-second-refused": ("%r = call i8 @1(i8 %x)\n  ret i8 %r", "f", False),
    }
    for n, (tail, post, want) in {**cases, **heap, **names}.items():

        def st(n=n, tail=tail, post=post, want=want):
            d = workdir("selftest", "ir", n)
            (d / "S.cry").write_text(
                "module S where\nf : [8] -> [8] -> Bit\nf x r = r == (if x < 255 then x + 1 else 0)\ng : [8] -> [8] -> Bit\ng x r = r == x + 1\nh : [8] -> [8] -> Bit\nh x r = r == (x >> (1 : [8]))\np : [8] -> [8] -> Bit\np x r = r == x\nisZeroResult : [8] -> [8] -> Bit\nisZeroResult x r = r == 0\n"
            )
            ret = "noundef i8" if n in guarded else "i8"
            (d / "s.ll").write_text(
                f'target triple = "{cfg.triple}"\ndefine {ret} @s(i8 %x) {{\nentry:\n  {head}{tail}\n}}\n' + (pair if n in names else "")
            )
            (d / "sound.toml").write_text(
                f'[unit]\nlanguage = "ir"\nmodes = ["embedded"]\nheap = {"true" if n in heap else "false"}\nsources = []\nspec = "S.cry"\n[[contract]]\nsymbol = "s"\nparams = ["x:i8"]\nret = "i8"\npost = "{post}"\n'
            )
            ok, _, log = Unit(d).verify(0, Cfg("ir", n, "O"), Built(d, d / "s.ll", [], d / "s.ll", None), d)
            if n in guarded and not want and ("Unsigned division by zero" not in log or "Counterexample" not in log):
                raise Fail(f"expected a definedness counterexample for {n}: {log[-500:]}")
            if ok != want or (not ok and "Proof failed" not in log and "evaluate poison value" not in log):
                raise Fail(f"wanted {'accept' if want else 'refuse'}: {log[-500:]}")
            return "accepted" if ok else "refused"

        T.append((f"encoding/{n}", st))
    return T


def unselected(us, sel):
    """What the selection leaves out, so that a partial run says it is one."""

    def skip(why):
        def f():
            raise Skip(why)

        return f

    T = []
    for u in us:
        for m in sel[0]:
            if m not in u.modes and not any(b["mode"] == m for b in u.builds.values()):
                T.append((f"select/{u.name}/{m}", skip(f"{u.name} does not support {m} mode (modes in sound.toml)")))
        for a in sel[1]:
            if "standard" in sel[0] and "standard" in u.modes and a not in LOCK["targets"]["standard"]:
                T.append((f"select/{u.name}/standard/{a}", skip(f"there is no standard-mode {a} target")))
        for n, b in u.builds.items():
            if b["mode"] not in sel[0] or b["arch"] not in sel[1]:
                T.append((f"select/{u.name}/{n}", skip(f"{u.name}: build {n} is for {b['mode']} {b['arch']}")))
        if u.partial:
            T.append(
                (
                    f"select/{u.name}/partial",
                    skip(f"{u.name} is partial: {u.left} functions have no contract, and nothing is known about them"),
                )
            )
    return T
