"""Design by contract: contracts written in Swift, in the function they describe.

library/Sound.swift has the vocabulary (require, ensuring, throwing, old, holds, check, Invariant). There it
does nothing. Here the compiler's AST says where each contract is and what every name in it means,
and the contract's own text goes into a generated harness, so its meaning is swiftc's and not ours:

    read the arguments; stop if an invariant or a `require` is false; call; `sound_broken_N()` if an
    `ensuring` or an invariant is false

`sound_broken_N` has no definition. SAW proves that no input reaches one, nor a trap. Each condition is
a function of its own that takes everything by value, so a condition with a side effect does not compile.

There are two proofs. `prove` is about each public function in the IR that ships, where contracts are
erased. `checked` is about the same source with every `require` and `check` turned into an obligation:
it shows that callers meet the preconditions of what they call, and it covers internal functions.

A unit can bring a model of its environment: Swift functions that stand in for the C or hardware
functions the code calls. They are part of the harness, never of the core. Their `require`s are
obligations in both proofs, and `arbitrary()` in them is any value.
"""

import re

from . import lemmaswift
from .common import ROOT, SWIFT_BIN, Fail, Once, run, workdir
from .harness import Buffer, SwiftGen, swift_file
from .swift import STRICT, Cfg, Fn, edited, ident, swiftc, unveil

USR = "s:5Sound"
HEAD = ("require", "ensuring", "throwing", "holds")
STATEMENTS = (*HEAD, "check")
INVARIANT = "s:5Sound9InvariantP"
_libs = {}


def library(cfg):
    """The compiled `Sound` module for one configuration. -> its directory"""

    def go():
        d = workdir("Sound", cfg.mode, cfg.arch, cfg.opt)
        swiftc(
            [ROOT / "library/Sound.swift"],
            cfg,
            "-c",
            d / "Sound.o",
            [*STRICT, "-emit-module", "-emit-module-path", d / "Sound.swiftmodule"],
            "Sound",
        )
        if "sound_arbitrary" in run([SWIFT_BIN / "llvm-nm", d / "Sound.o"])[1]:  # a product links this
            raise Fail("Sound.o needs sound_arbitrary, so no program could link it")
        return d

    cfg = Cfg(cfg.mode, cfg.arch, cfg.opt)
    return _libs.setdefault(cfg, Once(go)).get()


def nodes(n):
    if isinstance(n, list):
        for x in n:
            yield from nodes(x)
    elif isinstance(n, dict):
        yield n
        for v in n.values():
            if isinstance(v, (list, dict)):
                yield from nodes(v)


def callee(n):
    """The name of the Sound function a call calls, or None"""
    d = n.get("fn", {}).get("decl", {}) if n.get("_kind") == "call_expr" and isinstance(n.get("fn"), dict) else {}
    return d.get("base_name") if str(d.get("decl_usr", "")).startswith(USR) else None


class Site:
    """One require, ensuring, holds or check."""

    def __init__(self, kind, path, text, node):
        self.kind, self.path, self.node = kind, path, node
        self.start, self.end = node["range"]["start"], node["range"]["end"] + 1
        self.file, self.line = text, text[: self.start].count(b"\n") + 1
        self.usr = node["fn"]["decl"]["decl_usr"]
        if not text[self.start :].startswith(kind.encode()):
            raise Fail(f"{path.name}:{self.line}: write {kind} without a module name")

    def argument(self, edits=()):
        """The text of the condition, with [(position, length, replacement)] applied."""
        t, at = self.file[self.start : self.end], self.start
        for p, n, new in sorted(set(edits), reverse=True):
            t = t[: p - at] + new.encode() + t[p - at + n :]
        s = t.decode()[len(self.kind) :].strip()
        return s[1:-1].strip() if s.startswith("(") else s

    def __str__(self):
        if self.kind == "holds":
            return "returns true"
        t = " ".join(self.argument().split())
        m = re.fullmatch(r"\{ ?(?:\([^()]*\) (?:-> \S+ )?in )?(.*?) ?\}", t)
        return m.group(1) if m else t


class Func:
    """One function, method, static function or initializer, with its contracts."""

    def __init__(self, p, d, owner, path, text, embedded):
        self.d, self.path, self.owner, self.usr = d, path, owner, d["usr"]
        init = d["_kind"] == "constructor_decl"
        base = "init" if init else ident(d)
        args = "".join((a or "_") + ":" for a in d["name"].get("args", []))
        self.short = (owner + "." if owner else "") + base
        self.generic = bool(d.get("generic_signature"))
        self.kind = "init" if init else "static" if d.get("static") else "method" if owner else "func"
        self.access, self.base = d["access"], base
        self.exported = any(a["_kind"] == "export_attr" and a.get("kind") == "interface" for a in d.get("attrs", []))
        self.c = next((a["name"] for a in d.get("attrs", []) if a["_kind"] == "cdecl_attr" and a.get("name")), None)
        sil = [a["name"] for a in d.get("attrs", []) if a["_kind"] == "silgen_name_attr"]
        usr = d["usr"][2:]
        self.symbol = self.c or sil[0] if self.c or sil else ("$e" if embedded else "$s") + (usr[:-1] + "C" if init else usr)
        self.full = f"{self.short}({args})"
        body = d.get("body") or {}
        self.pre, self.post = [], []
        self.sites, head = [], True
        for e in body.get("elements", []):
            k = callee(e)
            head = head and k in HEAD
            if head:
                self.sites.append(Site(k, path, text, e))
        self.checks = [Site("check", path, text, n) for n in nodes(body) if callee(n) == "check"]
        self._p = p

    def call(self, on, args):
        """A call by name, as Swift source"""
        if re.match(r"\w", self.base):
            return f"{on}{self.base}({', '.join(args)})"
        args = [a.removeprefix("&") for a in args]
        return f"({args[0]} {self.base} {args[1]})" if len(args) == 2 else f"({self.base}{args[0]})"

    def signature(self):
        """-> (self as (Ty, inout) or None, Fn). Only for a function that is verified: it needs types the harness can build."""
        p, d = self._p, self.d
        ps = [
            (x.get("apiName", ""), ident(x) if x.get("name") else f"a{i}", p.demangled(x["interface_type"]), bool(x.get("inout")))
            for i, x in enumerate(d.get("params", {}).get("params", []))
        ]
        me = p.type(self.owner if self.owner.startswith("Swift.") else f"{p.module}.{self.owner}") if self.owner else None
        res = (
            p.demangled(d["result"])
            if self.kind != "init"
            else me
            if not d.get("failable")
            else p.type(f"Swift.Optional<{self.owner if self.owner.startswith('Swift.') else p.module + '.' + self.owner}>")
        )
        slf = (me, bool(d.get("implicit_self_decl", {}).get("inout"))) if self.kind == "method" else None
        return slf, Fn(
            self.full,
            self.symbol,
            ps,
            res,
            self.access in ("public", "open"),
            self.exported or bool(self.c),
            p.demangled(d["thrown_type"]) if d.get("thrown_type") else None,
        )


class Harness:
    """What proves one function. `checked`: call the function by name in the checked source; otherwise
    call the shipped symbol."""

    def __init__(self, front, f, k, checked):
        self.func, self.checked, self.front = f, checked, front
        self.slf, self.fn = f.signature()
        self.entry, self.vacuity, self.core = f"sound_h_{k}", f"sound_v_{k}", f"sound_core_{k}"
        self.inp, self.out, self.gen = Buffer("i"), Buffer("o"), SwiftGen()
        self.verdict = self.out.add("verdict", 8)
        self.reasons = {}
        self.k = k
        self.ins = ([("self", self.slf[0], self.inp.shape(self.slf[0], "self"))] if self.slf else []) + [
            (n, t, self.inp.shape(t, n)) for _, n, t, _ in self.fn.params
        ]
        self.text = self.generate()

    def broken(self, why):
        n = self.front.reason(why)
        self.reasons[n] = why
        return f"sound_broken_{n}()"

    def generate(self):
        f, fn, k, has = self.func, self.fn, self.k, self.front.has_invariant
        where = f"{f.path.name}:"
        static = "static " if f.kind in ("static", "init") else ""
        on = {"func": "", "method": "me.", "static": f.owner + ".", "init": f.owner + "."}[f.kind]
        res = fn.result.swift if fn.result else "()"
        ps = [(n, t) for _, n, t, _ in fn.params]
        ios = [(n, t) for _, n, t, io in fn.params if io]
        effect = f" throws({fn.throws.swift})" if fn.throws else ""
        names = {n for n, _ in ps}

        # The conditions
        reqs = [s for s in f.sites if s.kind == "require"] + f.pre
        post, threw = [(s, s.expression) for s in f.post], []
        for s in f.sites:
            if s.kind == "throwing" and not fn.throws:
                raise Fail(f"{where}{s.line}: {f.full} does not throw")
            if s.kind == "holds":
                if fn.result is None or fn.result.kind != "bool":
                    raise Fail(f"{where}{s.line}: holds() needs a function that returns Bool")
                post.append((s, "sound_result"))
            if s.kind in ("ensuring", "throwing"):
                for c in nodes(s.node):
                    if c.get("_kind") == "closure_expr" and (
                        dup := names & {ident(x) for x in (c.get("params") or {}).get("params", []) if x.get("name")}
                    ):
                        raise Fail(f"{where}{s.line}: {', '.join(sorted(dup))} already names a parameter of {f.full}")
                arg = s.argument(self.old_edits(s, {n for n, _ in ios}))
                if s.kind == "throwing":
                    threw.append((s, f"sound_test(sound_error, {arg})"))
                else:
                    post.append((s, f"sound_test(sound_result, {arg})" if "xXE" in s.usr else f"sound_test({arg})"))
        if fn.throws and post and not threw:
            raise Fail(
                f"{where}{post[0][0].line}: {f.full} throws, and its contract does not say when: add throwing {{ (e: {fn.throws.swift}) in .. }}"
            )
        L = [f"  @inline(__always) {static}func sound_req_{k}({', '.join(f'_ {n}: {t.swift}' for n, t in ps)}) -> Bool {{"]
        L += [f"    if !({s.argument()}) {{ return false }}" for s in reqs] + ["    return true", "  }"]
        olds = ([("sound_old_self", self.slf[0])] if self.slf else []) + [("sound_old_" + n, t) for n, t in ios]
        for name, conds, last in [(f"sound_post_{k}", post, ("sound_result", res))] + (
            [(f"sound_threw_{k}", threw, ("sound_error", fn.throws.swift))] if fn.throws else []
        ):
            sig = ", ".join(f"_ {n}: {t}" for n, t in [(n, t.swift) for n, t in ps + olds] + [last])
            L += [f"  @inline(__always) {static}func {name}({sig}) {{"]
            L += [
                f"    if !({e}) {{ {self.broken(f'{where}{s.line}: ' + ('what holds when it throws' if s.kind == 'throwing' else 'postcondition') + f' of {f.full}: {s}')} }}"
                for s, e in conds
            ] + ["  }"]
        if not self.checked:
            mut = "mutating " if self.slf and self.slf[1] else ""
            L.append(
                f'  @_silgen_name("{self.core}") {static}{mut}func {self.core}('
                + ", ".join(f"_ {n}: {'inout ' if io else ''}{t.swift}" for _, n, t, io in fn.params)
                + f"){effect} -> {res}"
            )
        head = [f"extension {f.owner} {{", *L, "}"] if f.owner else L

        # Reading the arguments, for the proof and for the check that the precondition can be met
        g = self.gen
        vals = [g.read(t, sh) for _, t, sh in self.ins]
        load, g.lines = g.lines, []
        me = vals.pop(0) if self.slf else None
        pre = " && ".join(
            [f"sound_inv({v})" for v, (_, t, _) in zip(([me] if me else []) + vals, self.ins, strict=True) if has(t)]
            + [f"{on.replace('me.', str(me) + '.')}sound_req_{k}({', '.join(vals)})"]
        )
        self.needs = bool(reqs) or "sound_inv" in pre
        store = "    unsafe o.storeBytes(of: {}, as: UInt8.self)".format

        call, new = [], []
        for (label, _, _, io), v in zip(fn.params, vals, strict=True):
            if io:
                g.emit(f"var m_{v} = {v}")
            x = f"m_{v}" if io else v
            new.append(x)
            call.append((f"{label}: " if self.checked and label else "") + ("&" if io else "") + x)
        if self.slf:
            g.emit(f"{'var' if self.slf[1] else 'let'} me = {me}")
        shipped = f"{on}{self.core}({', '.join(call)})"
        invoke = shipped if not self.checked else f"{f.owner}({', '.join(call)})" if f.kind == "init" else f.call(on, call)
        changed = [("self", "me", self.slf[0])] if self.slf and self.slf[1] else []
        changed += [(n, x, t) for (_, n, t, io), x in zip(fn.params, new, strict=True) if io]

        def judge(name, last, after):
            for what, x, t in after:
                if has(t):
                    g.emit(f"if !sound_inv({x}) {{ {self.broken(f'{f.path.name}: {f.full} breaks the invariant of {what}: {t.swift}')} }}")
            g.emit(
                f"{on}{name}_{k}({', '.join(new + ([me] if me else []) + [v for v, p in zip(vals, fn.params, strict=True) if p[3]] + [last])})"
            )

        if fn.throws:
            g.emit(f"let r: {res}")
            g.emit(f"do{effect} {{ r = try {invoke} }} catch {{")
            judge("sound_threw", "error", changed + [("the error", "error", fn.throws)])
            g.emit("unsafe o.storeBytes(of: 1, as: UInt8.self); return }")
        else:
            g.emit(f"let r: {res} = {invoke}")
        judge("sound_post", "r", ([("the result", "r", fn.result)] if fn.result else []) + changed)
        run, g.lines = g.lines, []
        head_ = "(_ i: UnsafeRawPointer, _ o: UnsafeMutableRawPointer) {"
        E = [
            f'@_silgen_name("{self.entry}")',
            f"public func {self.entry}_{head_}",
            *load,
            f"  if !({pre}) {{",
            store(2),
            "    return",
            "  }",
            *run,
            store(1),
            "}",
        ]
        self.reach = self.front.reason("(reachable)")
        E += [
            f'@_silgen_name("{self.vacuity}")',
            f"public func {self.vacuity}_{head_}",
            *load,
            f"  if {pre} {{ sound_broken_{self.reach}() }}",
            store(2),
            "}",
        ]
        return "\n".join(head + E) + "\n"

    def old_edits(self, s, inouts):
        """Inside old(..), `self` and the inout parameters mean their first values."""
        E = []
        for c in nodes(s.node):
            if callee(c) != "old":
                continue
            for r in nodes(c.get("args", c)):
                name = r.get("decl", {}).get("base_name") if r.get("_kind") == "declref_expr" else None
                at = r.get("range", {}).get("start")
                if name == "self":
                    E.append((at, 0, "sound_old_self.") if r.get("implicit") else (at, 4, "sound_old_self"))
                elif name in inouts:
                    E.append((at, len(name.encode()), f"sound_old_{name}"))
        return E

    def swift(self):
        return self.text


class Front:
    """The contracts of one unit in one configuration, and the harness files made from them."""

    def __init__(self, p, asts, embedded, proofs=(), models=(), partial=False, exports=None):
        """proofs: files among the asts that are not part of the core. models: the asts of the environment,
        which is a module of its own. partial: only functions with a contract are verified."""
        self.p, self.whys, self.funcs, self.refs, self.rules, self._inv, self.invs = p, [], [], {}, [], {}, []
        self.texts = {path: path.read_bytes() for path, _ in [*asts, *models]}
        self.models, self.proofs, self.visible, self.conformers = {path for path, _ in models}, set(proofs), unveil(asts), set()
        for n in nodes([tree for _, tree in asts]):
            if any(
                c.get("protocol") == INVARIANT and c.get("source_kind") == "explicit"
                for c in (n.get("inherits") or {}).get("conformances", [])
            ):
                self.conformers |= {c["type"] for c in n["inherits"]["conformances"] if c.get("protocol") == INVARIANT}
        self.conformers = {id(d) for d in p.decls.values() if d["interface_type"].replace("mD", "D") in self.conformers}
        for path, tree in [*asts, *models]:
            self.scan(tree["items"], "", path, embedded)
        self.selected = {}
        lemmaswift.attach(self, asts, exports or {})
        self.modelled = {f.symbol: f for f in self.funcs if f.path in self.models and f.symbol[0] != "$"}
        for n, f in self.modelled.items():  # a call to the declaration is a call to the model
            self.refs["c:@F@" + n] = {f.usr}
            for g in self.funcs:
                if g.symbol == n and g is not f:
                    self.refs[g.usr].add(f.usr)
        if partial:
            self.rules = []
        placed = {(s.path, s.start) for f in self.funcs for s in f.sites + f.checks}
        for path, tree in [*asts, *models]:
            text, inside = (
                self.texts[path],
                [(s.start, s.end) for f in self.funcs for s in f.sites if s.path == path and s.kind in ("ensuring", "throwing")],
            )
            # Every mention of a contract function, however it is written: one that is not understood must
            # not be ignored.
            for n in nodes(tree):
                d = n.get("decl") if isinstance(n.get("decl"), dict) else {}
                k = d.get("base_name") if str(d.get("decl_usr", "")).startswith(USR) else None
                at = n.get("range", {}).get("start", 0)
                if k in STATEMENTS and (path, at) not in placed:
                    self.rules.append(
                        f"{path.name}:{text[:at].count(10) + 1}: {k} "
                        + (
                            "goes in a function, method or initializer"
                            if k == "check"
                            else "goes at the start of a function, method or initializer"
                        )
                    )
                if k == "old" and not any(a <= at < b for a, b in inside):
                    self.rules.append(f"{path.name}:{text[:at].count(10) + 1}: old(..) has a meaning only in ensuring and throwing")
        seen = {}
        for f in self.funcs:
            seen.setdefault((f.path in self.models, f.short), []).append(f)
        for f in self.funcs:
            f.name = f.short if len(seen[f.path in self.models, f.short]) == 1 else f.full
        # A private function is covered inside its callers. It is verified by itself when it has a contract.
        # A generic one has no code of its own: it is covered where it is used at a concrete type.
        core = [f for f in self.funcs if f.path not in self.models and f.d.get("body")]
        for f in core:
            if f.generic and any(s.kind != "require" for s in f.sites):
                self.rules.append(
                    f"{f.path.name}: {f.full} is generic, so only require and check have a meaning in it. State the rest in a function at a concrete type."
                )
        self.open = [
            f for f in core if not f.generic and (f.access not in ("private", "fileprivate") or any(s.kind != "require" for s in f.sites))
        ]
        if partial:
            self.open = [f for f in self.open if f.sites or f.checks or f.post]
        called = lambda f: any(f.usr in r for u, r in self.refs.items() if u != f.usr)
        for f in list(self.open):  # a parameter the harness cannot make, such as a closure
            try:
                f.signature()
            except Fail as e:
                if f.access in ("public", "open") or any(s.kind != "require" for s in f.sites) or not called(f):
                    raise Fail(f"{f.path.name}: {f.full}: {e}") from e
                self.open.remove(f)  # it is covered inside its callers
        self.rules += [
            f"{f.path.name}: {f.full} is public, but this file is not part of the core"
            for f in self.open
            if f.path in self.proofs and f.access in ("public", "open")
        ]
        self.left = len([f for f in core if f not in self.open and f.path not in self.proofs])
        whys = lambda f, s: self.reason(
            f"{s.path.name}:{s.line}: " + (f"precondition of {f.full}" if s.kind == "require" else f"check in {f.full}") + f": {s}"
        )
        sites = lambda f: f.checks + [s for s in f.sites if s.kind == "require"]
        self.model_sites = [(s, whys(f, s)) for f in self.funcs if f.path in self.models for s in sites(f)]
        self.public = [f for f in self.open if f.access in ("public", "open")]
        self.shipped = [Harness(self, f, k, False) for k, f in enumerate(self.public)]
        nship = len(self.whys)
        self.checked = [Harness(self, f, k, True) for k, f in enumerate(self.open) if f not in self.public or self.obligations(f)]
        self.sites = [(s, whys(f, s)) for f in core for s in sites(f)]
        # Comments never execute. Only the checked copy turns them into callee
        # obligations, preserving Swift's implicit return and original line numbers.
        self.entry_checks = {}
        for f in core:
            if f.pre:
                body = f.d["body"]
                pos = body["range"]["start"] + 1
                checks = []
                for clause in f.pre:
                    n = self.reason(f"{f.path.name}:{clause.line}: precondition of {f.full}: {clause}")
                    checks.append(f"if !({clause.expression}) {{ sound_broken_{n}() }};")
                first = body["elements"][0]
                if first["_kind"] == "return_stmt" and first.get("implicit"):
                    checks.append("return")
                self.entry_checks.setdefault(f.path, set()).add((pos, 0, " " + " ".join(checks) + " "))
        self.nship = nship

    def reason(self, why):
        self.whys.append(why)
        return len(self.whys) - 1

    def scan(self, items, owner, path, embedded):
        for d in items:
            k = d.get("_kind")
            if k in ("func_decl", "constructor_decl", "var_decl") and d.get("usr"):
                self.refs[d["usr"]] = {n["decl_usr"] for n in nodes(d) if n.get("decl_usr")}
            if k == "var_decl" and not owner and d["access"] in ("public", "open") and d.get("readImpl") != "stored":
                self.rules.append(f"{path.name}: {ident(d)} is a public computed variable, which is not verified. Make it a function.")
            if k == "extension_decl":
                q = self.p.extended(d)
                if d.get("generic_signature"):
                    continue
                if q in self.p.decls and self.conforms(self.p.decls[q]):
                    self.invs += [m["usr"] for m in d.get("members", []) if m.get("_kind") == "var_decl" and ident(m) == "invariant"]
                self.members(d, q, path)
                self.scan(d.get("members", []), q + ".", path, embedded)
            elif k in ("struct_decl", "enum_decl"):
                q = owner + ident(d)
                inv = self.conforms(d)
                self.invs += [m["usr"] for m in d.get("members", []) if inv and m.get("_kind") == "var_decl" and ident(m) == "invariant"]
                self.members(d, q, path)
                self.scan(d.get("members", []), q + ".", path, embedded)
            elif k in ("func_decl", "constructor_decl") and not d.get("implicit"):
                self.funcs.append(Func(self.p, d, owner.rstrip("."), path, self.texts[path], embedded))

    def members(self, d, q, path):
        inv = q in self.p.decls and self.conforms(self.p.decls[q])
        for m in d.get("members", []):
            if m.get("_kind") not in ("var_decl", "subscript_decl") or m.get("implicit") or m["access"] not in ("public", "open"):
                continue
            if m["_kind"] == "subscript_decl" or m.get("readImpl") != "stored":
                n = "subscript" if m["_kind"] == "subscript_decl" else ident(m)
                if not (n == "invariant" and inv):
                    self.rules.append(
                        f"{path.name}: {q}.{n} is a public computed property or subscript, which is not verified. Make it a function."
                    )
            elif (
                inv
                and not m.get("immutable")
                and not any(a["_kind"] == "setter_access_attr" and a["access"] not in ("public", "open") for a in m.get("attrs", []))
            ):
                self.rules.append(
                    f"{path.name}: {q}.{ident(m)} can be set by a client, which could break the invariant. Declare it public internal(set) var."
                )

    def conforms(self, d):
        return id(d) in self.conformers

    def obligations(self, f):
        """Does f contain a check, or reach a function that has a check or a require?"""
        todo, seen = [f.usr, *self.invs], set()  # an invariant is a condition of every contract
        while todo:
            u = todo.pop()
            if u in seen:
                continue
            seen.add(u)
            todo += [x for x in self.refs.get(u, ()) if x in self.refs]
        by = {g.usr: g for g in self.funcs}
        reached = [by[u] for u in seen if u in by]
        return any(g.checks or (g is not f and (g.pre or any(s.kind == "require" for s in g.sites))) for g in reached)

    # ------------------------------------------------------------ invariants
    def has_invariant(self, t):
        if t is None:
            return False
        if t.swift not in self._inv:
            sub = [e for _, e in t.fields] + [e for _, ps in t.cases for _, e in ps] + ([t.elem] if t.elem else [])
            own = t.kind in ("struct", "enum") and self.conforms(self.p.decls[t.swift])
            self._inv[t.swift] = (own or any(self.has_invariant(e) for e in sub)) and (t, own)
        return bool(self._inv[t.swift])

    def invariants(self):
        """sound_inv(x), for every type that has an invariant or holds a value that does"""
        L = []
        for t, own in [x for x in self._inv.values() if x]:
            has, L2 = self.has_invariant, []
            test = lambda e: f"if !sound_inv({e}) {{ return false }}"
            if t.kind in ("struct", "tuple"):
                L2 += [test(f"x.{l or i}") for i, (l, e) in enumerate(t.fields) if has(e)]
            elif t.kind == "option":
                L2 += ["if let y = x { " + test("y") + " }"]
            elif t.kind == "array":
                L2 += [test(f"x[{i}]") for i in range(t.n)]
            else:
                cs = [(c, ps) for c, ps in t.cases if any(has(e) for _, e in ps)]
                if cs:
                    L2 += ["switch x {"] + [
                        f"case .`{c}`("
                        + ", ".join(f"let y{i}" if has(e) else "_" for i, (_, e) in enumerate(ps))
                        + "): "
                        + "; ".join(test(f"y{i}") for i, (_, e) in enumerate(ps) if has(e))
                        for c, ps in cs
                    ]
                    L2 += (["default: break"] if len(cs) < len(t.cases) else []) + ["}"]
            L += [
                f"@inline(__always) func sound_inv(_ x: {t.swift}) -> Bool {{",
                *["  " + l for l in L2],
                "  return " + ("x.invariant" if own else "true"),
                "}",
            ]
        return L

    # ------------------------------------------------------------ files
    def file(self, hs):
        ids = range(self.nship) if hs is self.shipped else range(len(self.whys))
        L = [
            "import Sound",
            swift_file(hs),
            *self.invariants(),
            "@inline(__always) func sound_test<R>(_ r: R, _ p: (R) -> Bool) -> Bool { p(r) }",
            "@inline(__always) func sound_test(_ p: () -> Bool) -> Bool { p() }",
            *(f'@_silgen_name("sound_broken_{n}") func sound_broken_{n}() -> Never' for n in ids),
        ]
        return "\n".join(L + (self.obliged(self.sites) if hs is self.checked else [])) + "\n"

    @staticmethod
    def obliged(sites):
        return [
            f"@inline(__always) func sound_{s.kind}_{n}(_ c: @autoclosure () -> Bool) {{ if !c() {{ sound_broken_{n}() }} }}"
            for s, n in sites
        ]

    def model_files(self, d):
        """The environment, with its require and check as obligations"""
        L = [f'@_silgen_name("sound_broken_{n}") func sound_broken_{n}() -> Never' for _, n in self.model_sites] + self.obliged(
            self.model_sites
        )
        (d / "sound_obligations.swift").write_text("\n".join(L) + "\n")
        return [*self.rewrite(d, "model"), d / "sound_obligations.swift"]

    def rewrite(self, d, what):
        """Copies of the sources. "blank": the core without contracts. "seen": what the harness is compiled
        with, where private is internal. "checked": the same, and require and check are obligations.
        "model": the environment, and they are obligations."""
        out, blank = [], what == "blank"
        for path, text in self.texts.items():
            if (path in self.models) != (what == "model") or (blank and path in self.proofs):
                continue
            sites = {s.start: (s, n) for s, n in {"checked": self.sites, "model": self.model_sites}.get(what, []) if s.path == path}
            if blank:
                sites = {s.start: (s, None) for f in self.funcs for s in f.sites + f.checks if s.path == path}
            if blank:
                E = {
                    (
                        at,
                        (end := s.end + len(re.match(rb"[ \t]*;?", text[s.end :])[0])) - at,
                        re.sub(rb"[^\n]", b" ", text[at:end]).decode(),
                    )
                    for at, (s, _) in sites.items()
                }
            else:
                E = {(at, len(s.kind), f"sound_{s.kind}_{n}") for at, (s, n) in sites.items()} | self.visible.get(path, set())
            if what == "checked":
                E |= self.entry_checks.get(path, set())
            text = edited(text, E)
            if blank:
                text = re.sub(rb"(?m)^[ \t]*//@[^\r\n]*", b"", text)
            p = d / path.name
            p.write_bytes(text)
            out.append(p)
        return out


def reason(h, log):
    """Why SAW refuted a function, or None if it did not"""
    if m := re.search(r"Failed to load function handle: sound_broken_(\d+)", log):
        return h.front.whys[int(m.group(1))]
    if m := re.search(r"error: in (\S+)\s+llvm\.trap\(\) called", log):
        what = "a trap: arithmetic overflow, division by zero, an index out of range, or a failed precondition()"
        return what + (", in a condition of the contract itself" if m.group(1) == h.entry and not h.checked else "")
    if re.search(r"Error during memory (load|store)|Memory (load|store) failed", log):
        return "a pointer used outside its object, or before the memory was written"
    return None
