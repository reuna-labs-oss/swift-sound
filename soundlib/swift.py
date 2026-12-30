"""The Swift compiler: configurations, the compiler and source gates, and types from the AST."""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .common import LINUX, LOCK, ROOT, SWIFT_BIN, Fail, run
from .ir import GROWS

_sdk = None


def sdk():
    global _sdk  # noqa: PLW0603
    if _sdk is None:
        _sdk = run(["xcrun", "--show-sdk-path"])[1].strip()
    return _sdk


@dataclass(frozen=True)
class Cfg:
    mode: str  # embedded | standard
    arch: str  # a target in toolchain.lock
    opt: str  # O | Osize
    build: str = ""  # a [[build]] of the unit; empty is the plain one

    def __str__(self):
        return "/".join(self.parts)

    @property
    def source(self):
        """What the source is compiled for, whatever the optimization level: the key of its AST"""
        return self.mode, self.arch + (f"-{self.build}" if self.build else "")

    @property
    def parts(self):
        return *self.source, self.opt

    @property
    def triple(self):
        t = LOCK["targets"].get(self.mode, {}).get(self.arch)
        if not t:
            raise Fail(f"no {self.mode} target for {self.arch}")
        return t

    @property
    def word(self):
        return 32 if self.arch in NARROW else 64

    def args(self):
        if self.mode == "embedded":
            return ["-enable-experimental-feature", "Embedded", "-target", self.triple]
        if LINUX:
            return ["-target", self.triple]
        return ["-sdk", sdk(), "-target", self.triple]


# The compiler's own diagnostics. Its -no-allocations is not used: it also refuses literals that the
# optimizer turns into constants. The IR gate, which refuses every runtime call, excludes allocation.
STRICT = ["-strict-memory-safety", "-Werror", "StrictMemorySafety"]


def swiftc(srcs, cfg, emit, out, extra=(), module="core"):
    rc, log = run(
        [
            SWIFT_BIN / "swiftc",
            *cfg.args(),
            "-wmo",
            "-parse-as-library",
            "-disable-stack-protector",
            "-module-name",
            module,
            "-" + cfg.opt,
            *extra,
            emit,
            *srcs,
            "-o",
            out,
        ]
    )
    if rc:
        errs = [l for l in log.splitlines() if "error:" in l]
        raise Fail("swiftc: " + ("\n".join(errs[:3]) if errs else log[-400:]))
    return out


# ---------------------------------------------------------------- the AST
def dump_ast(srcs, cfg, tmp, module="core", flags=(), beside=()):
    """-> [(path, ast)]. beside: other files of the module, which are not dumped"""
    res = []
    for s in srcs:
        out = tmp / f"{Path(s).stem}.ast.json"
        others = [*(x for x in srcs if x != s), *beside]
        rc, log = run(
            [
                SWIFT_BIN / "swift-frontend",
                "-dump-ast",
                "-dump-ast-format",
                "json",
                *cfg.args(),
                *flags,
                "-parse-as-library",
                "-module-name",
                module,
                "-primary-file",
                s,
                *others,
                "-o",
                out,
            ]
        )
        if rc:
            errs = [l for l in log.splitlines() if "error:" in l]
            raise Fail("swift: " + (errs[0] if errs else log[-400:]))
        res.append((Path(s), json.loads(out.read_text())))
    return res


_A = json.loads((ROOT / "soundlib/ast-allow.json").read_text())
AST_OK, AST_IMPLICIT, AST_WHY = set(_A["allow"]), set(_A["allow_implicit"]), _A["why"]


def growing(asts):
    """USRs of the functions that make an Array longer, themselves or through a function they call"""
    calls = {}

    def walk(n, fn):
        for x in n if isinstance(n, list) else n.values() if isinstance(n, dict) else ():
            walk(x, fn)
        if isinstance(n, dict) and n.get("_kind") == "declref_expr" and isinstance(d := n.get("decl"), dict):
            longer = d.get("base_name") in ("append", "insert", "+", "+=") and re.match(r"s:S[am]", d.get("decl_usr", ""))
            calls.setdefault(fn, set()).add("grows" if longer else d.get("decl_usr"))
            if longer:
                res.add(d["decl_usr"])

    def functions(n):
        for x in n if isinstance(n, list) else n.values() if isinstance(n, dict) else ():
            functions(x)
        if isinstance(n, dict) and n.get("_kind", "") in ("func_decl", "constructor_decl", "accessor_decl") and n.get("usr"):
            walk(n.get("body"), n["usr"])

    res = set()
    for _, tree in asts:
        functions(tree)
    while more := {f for f, c in calls.items() if f not in res and ("grows" in c or c & res)}:
        res |= more
    return res


def gate_ast(asts, contracts=False, unsafe=False, mode="embedded", heap=False):
    """Allowlist by node kind: an unlisted kind is refused, so a new language feature is outside the
    subset until someone adds it together with a construct test."""
    bad, longer = [], growing(asts) if heap else ()
    for path, tree in asts:
        text = path.read_bytes()

        def walk(n, loop=False, path=path, text=text):
            if isinstance(n, list):
                for x in n:
                    walk(x, loop)
            elif isinstance(n, dict):
                k = n.get("_kind", "")
                at = f"{path.name}:{text[: n.get('range', {}).get('start', 0)].count(10) + 1}"
                # Each node on its own: user code can sit inside a compiler-made node (the right
                # side of && is an autoclosure), so a parent's `implicit` excuses nothing.
                ok = k in AST_OK or (n.get("implicit") and k in AST_IMPLICIT)
                # A literal allocates when it makes an Array, and does not for an InlineArray or an OptionSet.
                ok = (
                    ok
                    or (k == "array_expr" and (heap or not re.match(r"\$[es]Say", str(n.get("type", "")))))
                    or (k == "unsafe_expr" and unsafe)
                )
                if contracts:
                    ok = ok or (k == "import_decl" and re.match(rb"import +Sound\b", text[n["range"]["start"] :]))
                if re.search(r"_(decl|expr|stmt)$", k) and not ok:
                    bad.append(f"{at}: {k} is outside the subset ({AST_WHY.get(k, 'not reviewed')})")
                if (
                    k.endswith("_decl")
                    and n.get("generic_signature")
                    and n.get("access") in ("public", "open")
                    and k in ("func_decl", "constructor_decl", "struct_decl", "enum_decl")
                ):
                    bad.append(f"{at}: a public generic is outside the subset: a client compiles its own copy, which was never proved")
                if k == "throw_stmt" and mode == "standard":
                    bad.append(f"{at}: throw is for Embedded mode only: in standard mode it calls the runtime")
                if (
                    k == "extension_decl"
                    and n.get("generic_signature")
                    and any(m.get("access") in ("public", "open") for m in n.get("members", []) if not m.get("implicit"))
                ):
                    bad.append(
                        f"{at}: a public member of a generic type or protocol is outside the subset: a client compiles its own copy, which was never proved"
                    )
                if k in ("func_decl", "accessor_decl", "constructor_decl") and (
                    n.get("async") or (n.get("throws") and not n.get("thrown_type"))
                ):
                    bad.append(f"{at}: async and untyped throws are outside the subset (write throws(E))")
                # The IR gate finds this too, unless the compiler unrolled the loop.
                d = n.get("decl")
                if loop and k == "declref_expr" and isinstance(d, dict) and d.get("decl_usr") in longer:
                    bad.append(f"{at}: {GROWS}")
                for v in n.values():
                    walk(v, loop or k in ("for_each_stmt", "while_stmt", "repeat_while_stmt"))

        walk(tree)
    if bad:
        raise Fail("outside the subset:\n" + "\n".join(bad[:5]) + (f"\n(+{len(bad) - 5} more)" if len(bad) > 5 else ""))


def unveil(asts):
    """-> {path: [(position, length, replacement)]} that turn `private` into `internal`. Only the harness is
    compiled from such a copy, so that it can build and read any value; the core is compiled as it is."""
    out = {}

    def walk(n, E):
        if isinstance(n, list):
            for x in n:
                walk(x, E)
        elif isinstance(n, dict):
            if n.get("_kind") in ("access_control_attr", "setter_access_attr") and (a := n.get("access_level") or n.get("access")) in (
                "private",
                "fileprivate",
            ):
                E.add((n["range"]["start"], len(a), "internal"))
            for v in n.values():
                walk(v, E)

    for path, tree in asts:
        walk(tree, out.setdefault(path, set()))
    return out


def unveiled(asts, d):
    """Copies of the sources with nothing private, in d"""
    for path, E in unveil(asts).items():
        (d / path.name).write_bytes(edited(path.read_bytes(), E))
    return [d / path.name for path, _ in asts]


def edited(text, edits):
    for at, n, new in sorted(edits, reverse=True):
        text = text[:at] + new.encode() + text[at + n :]
    return text


# ---------------------------------------------------------------- types
@dataclass
class Ty:
    kind: str  # int | bool | struct | enum | option | array | tuple
    swift: str  # how Swift spells it
    name: str = ""  # Cryptol name, for struct and enum
    bits: int = 0
    signed: bool = False
    n: int = 0
    elem: "Ty | None" = None
    fields: list = field(default_factory=list)  # struct, tuple: [(label, Ty)]
    cases: list = field(default_factory=list)  # enum: [(name, [(label, Ty)])]


@dataclass
class Fn:
    name: str  # decide(_:now:)
    symbol: str
    params: list  # [(api label or "", name, Ty, inout)]
    result: Ty | None  # None for ()
    public: bool
    exported: bool  # @export(interface)
    throws: Ty | None = None


ARCHS = list(LOCK["targets"]["embedded"])
NARROW = {"i686", "armv7em", "armv6m", "riscv32", "wasm32"}  # Int has 32 bits


INTS = {f"Swift.{u}Int{w}": (w, not u) for w in (8, 16, 32, 64) for u in ("U", "")} | {"Swift.UInt": (64, False), "Swift.Int": (64, True)}


def ident(n):
    return n["name"]["base_name"]["name"]


def _split(s):
    """Split at top-level commas."""
    out, depth, cur = [], 0, ""
    for i, ch in enumerate(s):
        depth += (ch in "(<[") - (ch in ")]" or (ch == ">" and s[i - 1] != "-"))
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return out + ([cur.strip()] if cur.strip() else [])


class Program:
    """The declarations of one module, as far as contracts need them."""

    def __init__(self, asts, module="core", word=64):
        self.word = word
        self.module, self.decls, self.fns, self.memo, self._dm = module, {}, {}, {}, {}
        funcs, mangled = [], set()

        ext = []

        def scan(items, prefix):
            for d in items:
                k = d.get("_kind")
                if k == "extension_decl":
                    ext.append(d)
                elif k in ("struct_decl", "enum_decl"):
                    q = prefix + ident(d)
                    self.decls[q] = d
                    scan(d.get("members", []), q + ".")
                elif k == "func_decl" and not prefix:
                    funcs.append(d)

        def collect(n):
            if isinstance(n, list):
                for x in n:
                    collect(x)
            elif isinstance(n, dict):
                for k, v in n.items():
                    if k in ("interface_type", "result", "thrown_type", "extended_type") and v and isinstance(v, str):
                        mangled.add(v)
                    elif isinstance(v, (dict, list)) and k != "body":
                        collect(v)

        for _, tree in asts:
            scan(tree["items"], "")
            collect(tree["items"])
        names = sorted(mangled)
        if names:
            rc, log = run([SWIFT_BIN / "swift-demangle", "-no-sugar", "-compact", *names])
            out = log.splitlines()
            if rc or len(out) != len(names):
                raise Fail("swift-demangle: unexpected output")
            # A private type is spelled `Outer.(Name in _HASH)`
            self._dm = dict(zip(names, (re.sub(r"\((\w+) in _[0-9A-F]+\)", r"\1", o) for o in out), strict=True))
        for d in ext:  # types and functions declared in an extension belong to the type
            scan(d.get("members", []), self.extended(d) + ".")
        self._funcs = funcs

    def extended(self, d):
        """The type an extension extends, as this module spells it"""
        return self._dm[d["extended_type"]].removeprefix(self.module + ".")

    def functions(self, embedded):
        for d in self._funcs:
            base = ident(d)
            full = base + "(" + "".join((a or "_") + ":" for a in d["name"].get("args", [])) + ")"
            at = d.get("attrs", [])
            sil = [a["name"] for a in at if a["_kind"] == "silgen_name_attr"]
            sym = sil[0] if sil else ("$e" if embedded else "$s") + d["usr"][2:]
            yield base, full, d, sym, any(a["_kind"] == "export_attr" and a.get("kind") == "interface" for a in at)

    def function(self, want, embedded):
        hits = [f for f in self.functions(embedded) if want in (f[0], f[1])]
        if len(hits) != 1:
            have = ", ".join(sorted(f[1] for f in self.functions(embedded))) or "none"
            raise Fail(f"function {want!r} matches {len(hits)} top-level functions (have: {have})")
        _, full, d, sym, exported = hits[0]
        ps = [
            (p.get("apiName", ""), ident(p) if p.get("name") else f"a{i}", self.type(self._dm[p["interface_type"]]), bool(p.get("inout")))
            for i, p in enumerate(d["params"]["params"])
        ]
        if d.get("thrown_type"):
            raise Fail(f"{full} throws: give it its contract in Swift, or return an enum")
        res = self._dm[d["result"]]
        return Fn(full, sym, ps, None if res == "()" else self.type(res), d["access"] in ("public", "open"), exported)

    def demangled(self, m):
        """The type a mangled name in the AST stands for; None for ()"""
        s = self._dm[m]
        return None if s == "()" else self.type(s)

    def parse(self, s):
        """A type as sound.toml spells it: Request, UInt64, InlineArray<4, Event>, Optional<Role>"""
        return self.type(
            re.sub(
                r"[A-Za-z_][\w.]*",
                lambda m: ("Swift." if re.fullmatch(r"U?Int\d*|Bool|InlineArray|Optional", m[0]) else self.module + ".") + m[0],
                s,
            )
        )

    def type(self, s):
        if s not in self.memo:
            self.memo[s] = self._type(s)
        return self.memo[s]

    def _type(self, s):
        if s in INTS:
            w, sg = INTS[s]
            if s in ("Swift.Int", "Swift.UInt"):
                w = self.word
            return Ty("int", s, bits=w, signed=sg)
        if s == "Swift.Bool":
            return Ty("bool", s)
        if m := re.fullmatch(r"Swift\.Optional<(.*)>", s):
            e = self.type(m.group(1))
            return Ty("option", e.swift + "?" if e.kind != "option" else f"Optional<{e.swift}>", elem=e)
        if m := re.fullmatch(r"Swift\.InlineArray<(\d+), (.*)>", s):
            e = self.type(m.group(2))
            if int(m.group(1)) == 0:
                raise Fail("an empty InlineArray has nothing to verify")
            return Ty("array", f"InlineArray<{m.group(1)}, {e.swift}>", n=int(m.group(1)), elem=e)
        if s.startswith("(") and s.endswith(")"):
            fs = []
            for p in _split(s[1:-1]):
                m = re.match(r"(\w+): (.*)", p)
                fs.append((m.group(1), self.type(m.group(2))) if m else ("", self.type(p)))
            return Ty("tuple", "(" + ", ".join((l + ": " if l else "") + t.swift for l, t in fs) + ")", fields=fs)
        q = s.removeprefix(self.module + ".")
        d = self.decls.get(q)
        if d is None:
            raise Fail(f"type {s} is not one a contract can use (integers, Bool, structs, enums, optionals, tuples and InlineArray are)")
        if (cs := (d.get("inherits") or {}).get("conformances")) and not any(c.get("protocol") == "s:s8CopyableP" for c in cs):
            raise Fail(f"{q} is noncopyable, so a contract cannot take one: state it in a function that makes one")
        t = Ty("struct" if d["_kind"] == "struct_decl" else "enum", q, name=q.replace(".", "_"))
        if t.kind == "struct":
            for m in d["members"]:
                if m.get("_kind") != "var_decl" or m.get("static") or m.get("readImpl") != "stored":
                    continue
                t.fields.append((ident(m), self.type(self._dm[m["interface_type"]])))
        else:
            for m in d["members"]:
                if m.get("_kind") != "enum_case_decl":
                    continue
                for e in m["elements"]:
                    ps = e.get("params", {}).get("params", [])
                    t.cases.append((ident(e), [(p.get("apiName", ""), self.type(self._dm[p["interface_type"]])) for p in ps]))
            if not 0 < len(t.cases) <= 255:
                raise Fail(f"enum {q}: needs 1 to 255 cases")
        return t
