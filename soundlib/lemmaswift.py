"""Translate a small, closed subset of LemmaSwift comments into Sound harness predicates.

Only the contract language is parsed here. Bind declarations and types using swiftc's AST.
Never splice unchecked annotation text into Swift. In particular specification arithmetic
in LemmaSwift is mathematical, so accepting Swift arithmetic here would change its meaning.
"""

import re
from dataclasses import dataclass

from .common import Fail

TOKEN = re.compile(r"\\result\b|[a-zA-Z_][a-zA-Z_0-9]*|0|[1-9][0-9]*|<==>|==>|==|!=|<=|>=|[!<>()]|&&|\|\|")
SCALARS = {"Bool", "UInt8", "UInt16", "UInt32", "UInt64", "Int32", "Int64"}
LEVELS = ({"<==>"}, {"==>"}, {"||"}, {"&&"}, {"==", "!=", "<", ">", "<=", ">="})


def predicate(source, names, post):
    """Preserve precedence, including right-associative implication. swiftc checks the types."""
    tokens = []
    at = 0
    while at < len(source):
        if source[at] in " \t":
            at += 1
            continue
        match = TOKEN.match(source, at)
        if not match or len(tokens) >= 128:
            raise Fail("unsupported or oversized LemmaSwift expression")
        tokens.append(match[0])
        at = match.end()
    tokens.reverse()

    def parse(level):
        if level == len(LEVELS):
            if not tokens:
                raise Fail("missing operand")
            t = tokens.pop()
            if t == "(":
                value = parse(0)
                if not tokens or tokens.pop() != ")":
                    raise Fail("unclosed parenthesis")
                return value
            if t == "!":
                return f"(!{parse(level)})"
            if post and t == r"\result":
                return "sound_result"
            if t in names or t in ("true", "false") or t.isdecimal():
                return t
            raise Fail(f"unsupported operand {t!r}")

        lhs = parse(level + 1)
        while tokens and tokens[-1] in LEVELS[level]:
            op = tokens.pop()
            rhs = parse(level if level < 2 else level + 1)
            if op == "==>":
                lhs = f"((!{lhs}) || {rhs})"
            else:
                lhs = f"({lhs} {'==' if op == '<==>' else op} {rhs})"
            if level == len(LEVELS) - 1:
                break  # comparisons do not chain
        return lhs

    result = parse(0)
    if tokens:
        raise Fail(f"unexpected token {tokens[-1]!r}")
    return result


@dataclass(frozen=True)
class Clause:
    kind: str
    line: int
    source: str
    expression: str

    def argument(self):
        return self.expression

    def __str__(self):
        return self.source


def blocks(path, text):
    """Map the first line after each uninterrupted directive block to its clauses."""
    pending, found = [], {}
    for line, raw in enumerate(text.decode().split("\n"), 1):
        if "//@" in raw:
            match = re.fullmatch(r"[ \t]*//@[ \t]*(verify|requires|ensures)(?:[ \t]+(.*?))?[ \t]*\r?", raw)
            if not match:
                raise Fail(f"{path.name}:{line}: unsupported or misplaced LemmaSwift directive")
            kind, arg = match[1], match[2] or ""
            if (not pending and (kind != "verify" or arg)) or (pending and (kind == "verify" or not arg)):
                raise Fail(f"{path.name}:{line}: expected one //@ verify followed by nonempty clauses")
            pending.append((line, kind, arg))
        elif pending:
            found[line], pending = pending, []
    if pending:
        raise Fail(f"{path.name}:{pending[0][0]}: orphan LemmaSwift directive")
    return found


def signature(f):
    if f.owner or f.generic or f.kind != "func" or f.access not in ("public", "internal") or not f.d.get("body"):
        raise Fail(f"{f.full}: expected a non-generic internal or public free function")
    _, fn = f.signature()
    if fn.throws or not fn.result or any(io for _, _, _, io in fn.params):
        raise Fail(f"{f.full}: expected a non-throwing scalar function")
    params = [(name, t.swift) for _, name, t, _ in fn.params]
    if any(t.removeprefix("Swift.") not in SCALARS for t in [fn.result.swift, *(t for _, t in params)]):
        raise Fail(f"{f.full}: LemmaSwift contracts need Bool or supported fixed-width integers")
    for p, (name, _) in zip(f.d.get("params", {}).get("params", []), params, strict=True):
        if (
            not p.get("name")
            or not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", name)
            or name.startswith("sound_")
            or name in ("true", "false", "_")
        ):
            raise Fail(f"{f.full}: expected named parameters outside the sound_ namespace")
    return params, fn.result.swift


def attach(front, asts, exports):
    """One explicit mapping can bind an internal function's contract to a public entry too.
    Prove both bodies independently. Never infer equivalence from the wrapper's spelling.
    """
    if not exports and not any(b"//@" in text for text in front.texts.values()):
        return
    if front.proofs or front.models or any(f.sites or f.checks for f in front.funcs):
        raise Fail("keep LemmaSwift contracts in a separate unit from native contracts, models and proofs")
    functions = {}
    for f in front.funcs:
        if f.short in functions or not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", f.short):
            raise Fail(f"{f.full}: LemmaSwift units require distinct free function names")
        functions[f.short] = f

    annotated = {}
    for path, tree in asts:
        text = front.texts[path]
        if any(item["_kind"] != "func_decl" for item in tree["items"]) or re.search(rb'/\*|"|#|\r(?!\n)', text):
            raise Fail(f"{path.name}: LemmaSwift units allow only free functions, line comments and unconditional code")
        pending = blocks(path, text)
        for f in front.funcs:
            if f.path != path:
                continue
            offset = min([f.d["range"]["start"], *(a["range"]["start"] for a in f.d.get("attrs", []) if "range" in a)])
            # swiftc starts an attribute range just after its @.
            if text[:offset].rsplit(b"\n", 1)[-1].removesuffix(b"@").strip():
                continue
            clauses = pending.pop(text[:offset].count(b"\n") + 1, None)
            if not clauses:
                continue
            params, _ = signature(f)
            names = {name for name, _ in params}
            for line, kind, arg in clauses[1:]:
                try:
                    clause = Clause(kind, line, arg, predicate(arg, names, kind == "ensures"))
                except Fail as e:
                    raise Fail(f"{path.name}:{line}: {e}") from e
                (f.pre if kind == "requires" else f.post).append(clause)
            if not f.post:
                raise Fail(f"{f.full}: include at least one //@ ensures")
            annotated[f.short] = f
        if pending:
            raise Fail(f"{path.name}:{next(iter(pending.values()))[0][0]}: orphan LemmaSwift directive")

    mapped = set()
    for name, target in exports.items():
        if name not in annotated or not isinstance(target, str) or target not in functions or target in annotated or target in mapped:
            raise Fail(f"invalid LemmaSwift export mapping {name} -> {target}")
        inner, entry = annotated[name], functions[target]
        if inner.access != "internal" or entry.access != "public" or not entry.exported or signature(inner) != signature(entry):
            raise Fail(
                f"{name} -> {target}: expected matching parameter names and types on an internal function and exported public function"
            )
        entry.pre, entry.post = inner.pre, inner.post
        mapped.add(target)
    for f in functions.values():
        if f.access == "public" and not f.post:
            raise Fail(f"{f.full}: public entry has no LemmaSwift contract or export mapping")
