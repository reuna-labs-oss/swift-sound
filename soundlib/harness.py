"""Contracts on Swift types.

The register layout of a Swift function is the compiler's business, so the compiler does it. For
each contract this writes a Swift function that reads the arguments field by field from a flat
buffer, calls the proved function, and writes the result field by field to another. The same
types are written as a Cryptol module for the specification to use. SAW proves the pair together;
the proved function's own IR is not touched.

    Swift                       Cryptol                              buffer
    UInt8 .. Int64, Int         [8] .. [64]                          the integer
    Bool                        Bit                                  a byte
    struct S { a, b }           type S = { a : .., b : .. }          its fields
    enum E { case x, y(T) }     enum E = E_x | E_y T                 case number, then every payload
    T?                          Option T                             0 or 1, then the payload
    InlineArray<N, T>           [N]T                                 N elements
    (A, B)                      (A, B)                               its elements

Every buffer is a valid value: a case number past the end means the last case, in both languages.
So a contract covers exactly the values Swift code can hold, and needs no validity precondition.
"""

from .common import Fail

KEYWORDS = {
    "as",
    "by",
    "case",
    "constraint",
    "deriving",
    "down",
    "else",
    "enum",
    "extern",
    "foreign",
    "hiding",
    "if",
    "import",
    "in",
    "include",
    "infix",
    "infixl",
    "infixr",
    "instance",
    "interface",
    "let",
    "module",
    "newtype",
    "of",
    "parameter",
    "pragma",
    "primitive",
    "private",
    "property",
    "submodule",
    "then",
    "type",
    "where",
    "x",
} - {"x"}


def field_name(l):
    return l + "_" if l in KEYWORDS else l


# ---------------------------------------------------------------- the buffer
class Leaf:
    def __init__(self, path, bits, n, off, cases=None, var="", signed=False):
        self.signed = signed
        self.path, self.bits, self.n, self.off, self.cases, self.var = path, bits, n, off, cases, var

    @property
    def size(self):
        return self.bits // 8 * (self.n or 1)


class Buffer:
    def __init__(self, prefix):
        self.prefix, self.leaves, self.end = prefix, [], 0

    def add(self, path, bits, n=0, cases=None, signed=False):
        a = bits // 8
        off = (self.end + a - 1) & -a
        leaf = Leaf(path, bits, n, off, cases, f"{self.prefix}{len(self.leaves)}", signed)
        self.leaves.append(leaf)
        self.end = off + leaf.size
        return leaf

    @property
    def size(self):
        return max(16, (self.end + 15) & ~15)

    def shape(self, t, path):
        """Lay out a value. -> a tree of leaves parallel to the type"""
        if t.kind == "int":
            return self.add(path, t.bits, signed=t.signed)
        if t.kind == "bool":
            return self.add(path, 8)
        if t.kind == "array":
            if t.elem.kind == "int":
                return self.add(path, t.elem.bits, t.n, signed=t.elem.signed)
            return [self.shape(t.elem, f"{path}[{i}]") for i in range(t.n)]
        if t.kind in ("struct", "tuple"):
            return [self.shape(f, f"{path}.{l or i}") for i, (l, f) in enumerate(t.fields)]
        if t.kind == "option":
            return [self.add(path + ".isSome", 8, cases=["nil", "some"]), self.shape(t.elem, path + "!")]
        return [self.add(path + ".case", 8, cases=[c for c, _ in t.cases])] + [
            [self.shape(p, f"{path}.{c}.{l or i}") for i, (l, p) in enumerate(ps)] for c, ps in t.cases
        ]


# ---------------------------------------------------------------- Swift
class SwiftGen:
    def __init__(self):
        self.lines, self.k, self.inits = [], 0, {}

    def fresh(self):
        self.k += 1
        return f"v{self.k}"

    def emit(self, s):
        self.lines.append("  " + s)

    def read(self, t, sh):
        """-> an expression of type t"""

        def at(leaf, i=0, ty=None):
            return f"unsafe i.load(fromByteOffset: {leaf.off + i * leaf.bits // 8}, as: {ty or 'UInt8'}.self)"

        if t.kind == "int":
            return self.let(t, at(sh, ty=t.swift))
        if t.kind == "bool":
            return self.let(t, f"({at(sh)}) != 0")
        if t.kind == "array":
            es = (
                [self.let(t.elem, at(sh, i, t.elem.swift)) for i in range(t.n)]
                if t.elem.kind == "int"
                else [self.read(t.elem, s) for s in sh]
            )
            return self.let(t, "[" + ", ".join(es) + "]")
        if t.kind == "tuple":
            return self.let(
                t, "(" + ", ".join((l + ": " if l else "") + self.read(f, s) for (l, f), s in zip(t.fields, sh, strict=True)) + ")"
            )
        if t.kind == "struct":
            self.inits[t.swift] = t
            return self.let(
                t,
                f"{t.swift}("
                + ", ".join(f"sound{i}: {self.read(f, s)}" for i, ((_, f), s) in enumerate(zip(t.fields, sh, strict=True)))
                + (")" if t.fields else "sound: ())"),
            )
        if t.kind == "option":
            p = self.read(t.elem, sh[1])
            return self.let(t, f"({at(sh[0])}) != 0 ? .some({p}) : .none")
        ps = [[self.read(p, s) for (_, p), s in zip(c[1], cs, strict=True)] for c, cs in zip(t.cases, sh[1:], strict=True)]
        tag, v = self.let(None, at(sh[0])), self.fresh()
        self.emit(f"let {v}: {t.swift}")
        self.emit(f"switch {tag} {{")
        for i, ((c, args), xs) in enumerate(zip(t.cases, ps, strict=True)):
            lab = "default" if i == len(t.cases) - 1 else f"case {i}"
            call = f"({', '.join((l + ': ' if l else '') + x for (l, _), x in zip(args, xs, strict=True))})" if args else ""
            self.emit(f"{lab}: {v} = {t.swift}.`{c}`{call}")
        self.emit("}")
        return v

    def let(self, t, e):
        v = self.fresh()
        self.emit(f"let {v}{': ' + t.swift if t else ''} = {e}")
        return v

    def write(self, t, e, sh):
        def put(leaf, x, i=0, ty="UInt8"):
            self.emit(f"unsafe o.storeBytes(of: {x}, toByteOffset: {leaf.off + i * leaf.bits // 8}, as: {ty}.self)")

        if t.kind == "int":
            put(sh, e, ty=t.swift)
        elif t.kind == "bool":
            put(sh, f"{e} ? 1 : 0")
        elif t.kind == "array":
            for i in range(t.n):
                put(sh, f"{e}[{i}]", i, t.elem.swift) if t.elem.kind == "int" else self.write(t.elem, f"{e}[{i}]", sh[i])
        elif t.kind in ("struct", "tuple"):
            for i, ((l, f), s) in enumerate(zip(t.fields, sh, strict=True)):
                self.write(f, f"{e}.{l or i}", s)
        elif t.kind == "option":
            v = self.fresh()
            self.emit(f"if let {v} = {e} {{")
            put(sh[0], "1")
            self.write(t.elem, v, sh[1])
            self.emit("} else {")
            put(sh[0], "0")
            self.zero(sh[1])
            self.emit("}")
        else:
            self.emit(f"switch {e} {{")
            for i, (c, args) in enumerate(t.cases):
                vs = [self.fresh() for _ in args]
                self.emit(f"case .`{c}`" + (f"({', '.join('let ' + v for v in vs)})" if vs else "") + ":")
                put(sh[0], str(i))
                for j, other in enumerate(sh[1:]):
                    for (_, p), v, s in zip(args, vs, other, strict=True) if j == i else ():
                        self.write(p, v, s)
                    if j != i:
                        self.zero(other)
            self.emit("}")

    def zero(self, sh):
        if isinstance(sh, list):
            for s in sh:
                self.zero(s)
        else:
            for i in range(sh.n or 1):
                self.emit(f"unsafe o.storeBytes(of: 0, toByteOffset: {sh.off + i * sh.bits // 8}, as: UInt{sh.bits}.self)")


class Harness:
    """One contract's harness: its Swift text, its buffers, and the Cryptol for both."""

    def __init__(self, fn, k):
        self.fn, self.entry, self.core = fn, f"sound_h_{k}", f"sound_core_{k}"
        self.inp, self.out = Buffer("i"), Buffer("o")
        g = self.gen = SwiftGen()
        self.ins = [(n, t, self.inp.shape(t, n)) for _, n, t, _ in fn.params]
        # What a contract sees after the inputs: the result, then every inout parameter's new value.
        self.outs = ([("result", fn.result, self.out.shape(fn.result, "result"))] if fn.result else []) + [
            (n, t, self.out.shape(t, n + "'")) for _, n, t, io in fn.params if io
        ]
        if not self.outs:
            raise Fail(f"{fn.name} returns nothing and has no inout parameter")
        args = []
        for (_, _, t, io), (_, _, sh) in zip(fn.params, self.ins, strict=True):
            v = g.read(t, sh)
            if io:
                g.emit(f"var m_{v} = {v}")
                v = f"m_{v}"
            args.append(("&" if io else "", v))
        call = f"{self.core}_({', '.join(a + v for a, v in args)})"
        g.emit(f"let r = {call}" if fn.result else call)
        vals = (["r"] if fn.result else []) + [v for a, v in args if a]
        for (_, t, sh), v in zip(self.outs, vals, strict=True):
            g.write(t, v, sh)

    def swift(self):
        ps = ", ".join(f"_ a{i}: {'inout ' if io else ''}{t.swift}" for i, (_, _, t, io) in enumerate(self.fn.params))
        ret = f" -> {self.fn.result.swift}" if self.fn.result else ""
        return (
            f'@_silgen_name("{self.core}") func {self.core}_({ps}){ret}\n@_silgen_name("{self.entry}")\n'
            f"public func {self.entry}_(_ i: UnsafeRawPointer, _ o: UnsafeMutableRawPointer) {{\n" + "\n".join(self.gen.lines) + "\n}\n"
        )

    def args(self):
        """The Cryptol expressions a specification is applied to."""
        return [cry_value(t, sh) for _, t, sh in self.ins], [cry_value(t, sh) for _, t, sh in self.outs]


def swift_file(hs):
    inits = {k: t for h in hs for k, t in h.gen.inits.items()}
    L = ["// Generated by sound. Not part of the core."]
    for q, t in inits.items():
        ps = ", ".join(f"sound{i}: {f.swift}" for i, (_, f) in enumerate(t.fields)) or "sound: ()"
        L.append(
            f"extension {q} {{\n  @inline(__always) init({ps}) {{ "
            + "; ".join(f"self.`{l}` = sound{i}" for i, (l, _) in enumerate(t.fields))
            + " }\n}"
        )
    return "\n".join(L + [h.swift() for h in hs])


# ---------------------------------------------------------------- Cryptol
def cry_type(t):
    if t.kind == "int":
        return f"[{t.bits}]"
    if t.kind == "bool":
        return "Bit"
    if t.kind == "array":
        return f"[{t.n}]{cry_atom(t.elem)}"
    if t.kind == "option":
        return f"Option {cry_atom(t.elem)}"
    if t.kind == "tuple":
        return "(" + ", ".join(cry_type(f) for _, f in t.fields) + ")"
    return t.name


def cry_atom(t):
    return f"({cry_type(t)})" if t.kind == "option" else cry_type(t)


def cry_value(t, sh):
    """Leaves -> a value of the Cryptol type"""
    if t.kind == "int":
        return sh.var
    if t.kind == "bool":
        return f"({sh.var} != 0)"
    if t.kind == "array":
        return sh.var if t.elem.kind == "int" else "[" + ", ".join(cry_value(t.elem, s) for s in sh) + "]"
    if t.kind == "tuple":
        return "(" + ", ".join(cry_value(f, s) for (_, f), s in zip(t.fields, sh, strict=True)) + ")"
    if t.kind == "struct":
        return (
            "{ " + ", ".join(f"{field_name(l)} = {cry_value(f, s)}" for (l, f), s in zip(t.fields, sh, strict=True)) + " }"
            if t.fields
            else "{}"
        )
    if t.kind == "option":
        return f"(if {sh[0].var} != 0 then Some {cry_value(t.elem, sh[1])} else None)"
    cs = [
        f"{t.name}_{c}" + "".join(" " + cry_value(p, s) for (_, p), s in zip(ps, ss, strict=True))
        for (c, ps), ss in zip(t.cases, sh[1:], strict=True)
    ]
    return "(" + "".join(f"if {sh[0].var} == {i} then {c} else " for i, c in enumerate(cs[:-1])) + cs[-1] + ")"


def cryptol_types(fns, extra=()):
    """The Cryptol module `Types` for every type the given functions (and lemmas) mention."""
    seen, L = {}, []

    def visit(t):
        for _, f in t.fields:
            visit(f)
        for _, ps in t.cases:
            for _, p in ps:
                visit(p)
        if t.elem:
            visit(t.elem)
        if t.name and t.name not in seen:
            seen[t.name] = t
            if t.kind == "struct":
                L.append(
                    f"type {t.name} = "
                    + ("{ " + ", ".join(f"{field_name(l)} : {cry_type(f)}" for l, f in t.fields) + " }" if t.fields else "{}")
                )
            else:
                L.append(
                    f"enum {t.name}\n  = "
                    + "\n  | ".join(f"{t.name}_{c}" + "".join(" " + cry_atom(p) for _, p in ps) for c, ps in t.cases)
                    + "\n  deriving (Eq)"
                )
        elif t.name and seen[t.name] is not t:
            raise Fail(f"two types are both called {t.name} in Cryptol")

    for f in fns:
        for _, _, t, _ in f.params:
            visit(t)
        if f.result:
            visit(f.result)
    for t in extra:
        visit(t)
    return "// Generated by sound from the Swift declarations. Do not edit.\nmodule Types where\n\n" + "\n\n".join(L) + "\n"


def forall(prop, types):
    """`prop` for every value of the Swift types. SAW cannot quantify over an enum, so this
    quantifies over the leaves, as a contract does."""
    b = Buffer("q")
    vals = [cry_value(t, b.shape(t, "")) for t in types]
    sig = " ".join(f"({l.var} : {f'[{l.n}]' if l.n else ''}[{l.bits}])" for l in b.leaves)
    return f"\\{sig} -> {prop} " + " ".join(f"({v})" for v in vals)


def spec_signature(f):
    """The Cryptol type a `spec` for this function has."""
    outs = ([f.result] if f.result else []) + [t for _, _, t, io in f.params if io]
    res = cry_type(outs[0]) if len(outs) == 1 else "(" + ", ".join(cry_type(t) for t in outs) + ")"
    return " -> ".join([cry_atom(t) for _, _, t, _ in f.params] + [res])
