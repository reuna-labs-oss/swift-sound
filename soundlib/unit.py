"""A unit: sources, a specification and contracts, from sound.toml. Building and proving one."""

import re
import threading
import tomllib
from pathlib import Path
from typing import Any

from . import dbc, harness, lemmaswift, raw
from .common import LOCK, SAW_BIN, SOLVER, Fail, Once, cryptol_env, run, workdir
from .ir import (
    HEAP_STATE,
    NAME,
    STATE,
    Module,
    arbitrary_poison,
    assemble,
    gate_ir,
    legalize,
    ll_sig,
    named_release,
    pointer_order,
    single_threaded,
    unnamed,
    unused_phi_poison,
)
from .swift import ARCHS, STRICT, Cfg, Program, dump_ast, gate_ast, swiftc, unveil, unveiled

KEYS = {
    "unit": {
        "sources",
        "lemmaswift",
        "spec",
        "module",
        "language",
        "modes",
        "swift_flags",
        "cryptol_path",
        "solver",
        "proofs",
        "models",
        "partial",
        "unsafe",
        "heap",
    },
    "build": {"name", "mode", "arch", "swift_flags"},
    "contract": {
        "function",
        "spec",
        "ensures",
        "requires",
        "discharged_by",
        "solver",
        "uncompared",
        "symbol",
        "params",
        "ret",
        "pre",
        "post",
        "align",
    },
    "lemma": {"name", "prop", "over", "solver"},
    "mutant": {"name", "kills", "find", "replace"},
    "refute": {"function", "because"},
}


# The harness is glue that never ships. Vectorizing it makes it harder for SAW to read, and merging
# similar harness functions into one makes that one call the core through a pointer.
GLUE = ["-Xllvm", "-swiftmergefunc-threshold=0", "-Xllvm", "-vectorize-slp=false", "-Xllvm", "-vectorize-loops=false"]


# SAW asks a solver which branches can be taken; Yices answers these many small questions faster.
PATHS = 'set_path_sat_solver "yices";'


class Unit:
    def __init__(self, d, name=None, *, extract=False):
        d = Path(d).resolve()
        t: dict[str, Any]
        if d.suffix == ".swift":  # one file with its contracts inside needs no sound.toml
            self.dir, self.name, t = d.parent, d.stem, {"unit": {"sources": [d.name]}}
        else:
            self.dir, self.name, t = d, d.name, tomllib.loads((d / "sound.toml").read_text())
        self.name = name or self.name
        for k, v in t.items():
            for x in v if isinstance(v, list) else [v]:
                if k not in KEYS or (bad := set(x) - KEYS[k]):
                    raise Fail(f"{self.name}/sound.toml: unknown {'section ' + k if k not in KEYS else 'key ' + ', '.join(sorted(bad))}")
        u = t["unit"]
        self.srcs = [self.dir / s for s in u["sources"]]
        self.module, self.raw = u.get("module", "core"), u.get("language") == "ir"
        self.flags, self.modes = u.get("swift_flags", []), u.get("modes", ["embedded", "standard"])
        self.dbc, self.spec = "spec" not in u, self.dir / u["spec"] if "spec" in u else None
        self.exports = u.get("lemmaswift", {})
        if "lemmaswift" in u and (not self.dbc or not isinstance(self.exports, dict) or not self.exports):
            raise Fail(f"{self.name}: lemmaswift expects a nonempty function-to-export table without spec")
        self.solver = u.get("solver", SOLVER)
        self.proofs, self.models = ([self.dir / s for s in u.get(k, [])] for k in ("proofs", "models"))
        self.partial, self.unsafe = u.get("partial", False), u.get("unsafe", False)
        self.heap = u.get("heap", False)
        if self.heap and ("standard" in self.modes or any(b.get("mode") == "standard" for b in t.get("build", []))):
            raise Fail(f"{self.name}: heap is for Embedded mode: in standard mode the runtime is not part of the program (set modes)")
        self.builds = {b["name"]: {"mode": "embedded", "swift_flags": [], **b} for b in t.get("build", [])}
        for n, b in self.builds.items():
            if not re.fullmatch(r"[\w-]+", n) or b.get("arch") not in LOCK["targets"].get(b["mode"], {}):
                raise Fail(f"{self.name}: build {n}: no {b['mode']} target for arch = {b.get('arch')!r}")
        if not self.dbc and (self.proofs or self.models or self.partial):
            raise Fail(f"{self.name}: proofs, models and partial are for contracts in Swift, not with `spec`")
        self.path = [self.dir] + [(self.dir / p).resolve() for p in u.get("cryptol_path", [])]
        self.contracts, self.lemmas, self.mutants = t.get("contract", []), t.get("lemma", []), t.get("mutant", [])
        self.refute = {r["function"]: r.get("because", "") for r in t.get("refute", [])}
        self._prep, self._built, self._proofs, self._specs, self._fronts, self._lock = {}, {}, {}, {}, {}, threading.Lock()
        self.found = None
        self._over = {}
        self.extracted = {}
        if extract and not self.dbc:
            raise Fail(f"{self.name}: --lemmaswift-extract needs a Swift contract unit")
        if self.dbc:
            self.discover(extract)
        names = {self.cname(c) for c in self.contracts} | {l["name"] for l in self.lemmas}
        names |= set(self.inside) if self.dbc else set()
        if not self.contracts and not self.dbc:
            raise Fail(f"{self.name}: no contracts")
        for c in self.contracts:
            n = f"{self.name}: {self.cname(c)}"
            if not self.raw and not self.dbc and ("spec" in c) == ("ensures" in c):
                raise Fail(f"{n}: give either `spec` (a function the result must equal) or `ensures` (a predicate)")
            if (c.get("requires") or c.get("pre")) and not c.get("discharged_by"):
                raise Fail(f"{n}: a precondition must say who discharges it (discharged_by)")
            for x in c.get("discharged_by", []):
                if not x.startswith("caller:") and x not in names:
                    raise Fail(f"{n}: discharged_by names no contract or lemma: {x}")
        for m in self.mutants:
            if m["kills"] not in names:
                raise Fail(f"{self.name}: mutant {m['name']} kills an unknown contract: {m['kills']}")

    # ------------------------------------------------------------ contracts in Swift
    def discover(self, extract=False):
        """A unit without a specification has its contracts in the source: one per public function."""
        if self.lemmas:
            raise Fail(f"{self.name}: a lemma needs `spec`; in Swift, write a function with holds()")
        given = {c["function"]: c for c in self.contracts}
        for c in self.contracts:
            if bad := set(c) - {"function", "solver", "uncompared"}:
                raise Fail(f"{self.name}: {c['function']}: {', '.join(sorted(bad))} belongs in the Swift source, or needs `spec`")
        fr = self.front(next(iter(self.configs(["embedded", "standard"], ARCHS, ["Osize"]))))
        if extract:
            self.extracted = lemmaswift.cross_check(fr)
        names = [f.name for f in fr.open]
        if not names:
            raise Fail(f"{self.name}: no functions to verify")
        if bad := (set(given) | set(self.refute) | {m["kills"] for m in self.mutants}) - set(names):
            raise Fail(f"{self.name}/sound.toml: no function {', '.join(sorted(bad))} (have: {', '.join(names)})")
        self.options, self.inside = given, [f.name for f in fr.open if f not in fr.public]
        self.contracts = [given.get(f.name, {"function": f.name}) for f in fr.public]
        self.checks, self.left = [h.func.name for h in fr.checked], fr.left

    def front(self, cfg):
        self.prep(cfg)
        return self._fronts[cfg.source]

    def read_contracts(self, srcs, cfg, d):
        """-> (asts, Front), with the harness files written to d"""
        asts = dump_ast(srcs, cfg, d, self.module, self.fl(cfg))
        if self.proofs:  # they can use what is private in the core
            (seen := d / "open").mkdir()
            asts += dump_ast(self.proofs, cfg, d, self.module, self.fl(cfg), unveiled(asts, seen))
        (env := d / "environment").mkdir()
        env = dump_ast(self.models, cfg, env, "environment", self.fl(cfg)) if self.models else []
        fr = dbc.Front(Program(asts, self.module, cfg.word), asts, cfg.mode == "embedded", self.proofs, env, self.partial, self.exports)
        (d / "sound_harness.swift").write_text(fr.file(fr.shipped))
        (d / "sound_checked.swift").write_text(fr.file(fr.checked))
        return asts, fr

    def build_checked(self, cfg, fr, td, d):
        """The source with its obligations and the harness, as one module."""
        (src := d / "checked").mkdir(exist_ok=True)
        try:
            text = swiftc(
                [*fr.rewrite(src, "checked"), td / "sound_checked.swift"],
                cfg,
                "-emit-ir",
                d / "checked.ll",
                [*self.fl(cfg), *GLUE],
                self.module,
            ).read_text()
        except Fail as e:
            raise Fail(f"a contract does not compile in the harness ({td / 'sound_checked.swift'}):\n{e}") from e
        mod = Module(text)
        core, keep = mod.slice(["@" + n for h in fr.checked for n in (h.entry, h.vacuity)])
        gate_ir(mod, keep, allow=broken(mod) | {"@" + n for n in fr.modelled}, heap=self.heap)
        core = self.environment(core, cfg, fr, d)
        (d / "checked.slice.ll").write_text(core)
        return Built(d, None, [], d / "checked.slice.ll", None)

    def environment(self, core, cfg, fr, d):
        """core, joined to the models of the functions it calls"""
        if not self.models:
            return core
        (src := d / "environment").mkdir(exist_ok=True)
        mod = Module(swiftc(fr.model_files(src), cfg, "-emit-ir", d / "environment.ll", [*self.fl(cfg), *GLUE], "environment").read_text())
        return join(core, mod)

    def checked_proof(self, name, cfg):
        def go():
            b = self.once(
                self._built,
                ("checked", cfg),
                lambda: self.build_checked(cfg, self.front(cfg), self.prep(cfg)[2], workdir(self.name, "checked", *cfg.source)),
            ).get()
            return self.settle(self.checked_harness(self.front(cfg), name), cfg, b, "k")

        return self.once(self._proofs, ("checked", name, cfg), go).get()

    @staticmethod
    def checked_harness(fr, name):
        return next(h for h in fr.checked if h.func.name == name)

    def settle(self, h, cfg, b, stem, vacuity=True):
        return self.attempt(
            f"{stem}{h.k}",
            b,
            b.dir,
            cfg,
            lambda bc, poison: typed_script(self, self.options.get(h.func.name, {}), h, bc, vacuity, poison, b.arbitrary, b.state),
            vacuity and h.needs,
        )

    def mutant_refuted(self, m, srcs, cfg, d):
        """-> the reason a mutant of a function with a Swift contract is refuted, or None"""
        name = m["kills"]
        if (
            any(c["function"] == name for c in self.contracts)
            and not self.proof(next(i for i, c in enumerate(self.contracts) if c["function"] == name), cfg)[0]
        ) or (name in self.checks and not self.checked_proof(name, cfg)[0]):
            raise Fail("the unmodified code does not prove, so this says nothing")
        td = d / "types"
        td.mkdir()
        _, fr = self.read_contracts(srcs, cfg, td)
        for h, build in [
            (next((h for h in fr.shipped if h.func.name == name), None), lambda: self.build(srcs, cfg, d, fr, td)),
            (next((h for h in fr.checked if h.func.name == name), None), lambda: self.build_checked(cfg, fr, td, d)),
        ]:
            if h:
                ok, _, log = self.settle(h, cfg, build(), "m", False)
                if not ok:
                    return dbc.reason(h, log) or raise_(Fail("not refuted: " + log[-400:]))
        return None

    def fl(self, cfg):
        """The unit's compiler flags. {dir} in one is the directory of sound.toml."""
        own = [*self.flags, *(self.builds[cfg.build]["swift_flags"] if cfg.build else [])]
        return [*(f.replace("{dir}", str(self.dir)) for f in own), *(["-I", dbc.library(cfg)] if self.dbc else [])]

    @staticmethod
    def cname(c):
        return c.get("symbol") or c["function"]

    def configs(self, modes, archs, opts):
        self.osize = "Osize" in opts
        return [Cfg(m, a, o) for m in modes if m in self.modes for a in archs if a in LOCK["targets"][m] for o in opts] + [
            Cfg(b["mode"], b["arch"], o, n) for n, b in self.builds.items() if b["mode"] in modes and b["arch"] in archs for o in opts
        ]

    def only_level(self, cfg):
        """Is this configuration the one that proves the source, when Osize is not selected?"""
        return cfg.opt == "O" and not self.osize

    def once(self, table, key, fn):
        with self._lock:
            return table.setdefault(key, Once(fn))

    # ------------------------------------------------------------ front end
    def prep(self, cfg):
        """-> (asts, harnesses, directory holding Types.cry), shared by the optimization levels"""

        def go():
            d = workdir(self.name, "types", *cfg.source)
            if self.dbc:
                asts, fr = self.read_contracts(self.srcs, cfg, d)
                found = ([f.name for f in fr.public], [h.func.name for h in fr.checked])
                if self.found not in (None, found):
                    raise Fail(f"{self.name}: the functions with contracts differ between modes, architectures or builds")
                self.found, self._fronts[cfg.source] = found, fr
                return asts, fr.shipped, d
            if self.raw:
                return None, None, d
            asts = dump_ast(self.srcs, cfg, d, self.module, self.fl(cfg))
            p = Program(asts, self.module, cfg.word)
            hs = [harness.Harness(p.function(c["function"], cfg.mode == "embedded"), i) for i, c in enumerate(self.contracts)]
            over = {l["name"]: [p.parse(t) for t in l["over"]] for l in self.lemmas if "over" in l}
            self._over[cfg.source] = over
            (d / "Types.cry").write_text(harness.cryptol_types([h.fn for h in hs], [t for ts in over.values() for t in ts]))
            (d / "sound_harness.swift").write_text(harness.swift_file(hs))
            return asts, hs, d

        return self.once(self._prep, cfg.source, go).get()

    def gate_source(self, cfg):
        """What the source says, without a build of its own"""
        asts, hs, _ = self.prep(cfg)
        own = [x for x in asts if x[0] not in self.proofs]
        if not self.partial:  # what the proofs reach, and the proofs themselves, are judged in their IR
            gate_ast(own, self.dbc, self.unsafe, cfg.mode, self.heap)
        if self.heap:  # the proof is of one thread, and a count of references looks like any other atomic in the IR
            for p, _ in own:
                if re.search(r"(?m)^[^/\n]*\bimport\s+(?:\w+\s+)?(?:Synchronization|_Concurrency|Builtin)\b", p.read_text()):
                    raise Fail(f"{p.name}: atomics and threads are outside the subset with heap = true, which assumes one thread")
        if self.dbc and (rules := self.front(cfg).rules):
            raise Fail("contracts:\n" + "\n".join(rules))
        for h in hs:
            if h.fn.public and not h.fn.exported:
                raise Fail(
                    f"{h.fn.name}: a public function needs @export(interface), or an importing client may inline a copy that was never proved"
                )

    def gate(self, cfg):
        self.gate_source(cfg)
        if self.partial:
            return "what the proofs reach is judged in its IR"
        extra = [*([] if self.unsafe else STRICT), *self.fl(cfg)]
        swiftc(self.srcs, cfg, "-emit-ir", workdir(self.name, "gate", *cfg.source) / "gate.ll", extra, self.module)
        return "in the subset"

    # ------------------------------------------------------------ building
    def build(self, srcs, cfg, d, fr=None, td=None):
        """-> Built. The core is compiled alone, exactly as it ships; the harness separately."""
        asts, hs, types = self.prep(cfg)
        td = td or types
        if self.dbc:
            fr = fr or self.front(cfg)
            hs = fr.shipped
        text = swiftc(srcs, cfg, "-emit-ir", d / "core.ll", self.fl(cfg), self.module).read_text()
        roots = [q("@" + h.fn.symbol) for h in hs]
        mod = Module(text)
        for r in roots:
            if r not in mod.funcs:
                raise Fail(
                    f"the compiled module does not define {r}: the compiler inlined or removed it. Mark it public and @export(interface)."
                )
        core, keep = mod.slice(roots)
        gate_ir(mod, keep, allow={"@" + n for n in fr.modelled} if fr else (), heap=self.heap)
        (d / "slice.ll").write_text(core)
        (seen := d / "seen").mkdir()
        if fr:
            srcs = fr.rewrite(seen, "seen")
        elif any(unveil(asts).values()):
            if srcs != self.srcs:  # a mutant
                asts = dump_ast(srcs, cfg, seen, self.module, self.fl(cfg))
            srcs = unveiled(asts, seen)
        b = Built(d, d / "slice.ll", [n for n in keep if n in mod.funcs], d / "slice.ll", None)
        try:
            ht = swiftc(
                [*srcs, td / "sound_harness.swift"], cfg, "-emit-ir", d / "harness.ll", [*self.fl(cfg), *GLUE], self.module
            ).read_text()
        except Fail as e:
            raise Fail(f"the generated harness does not compile ({td / 'sound_harness.swift'}):\n{e}") from e
        merged, alone = merge(core, mod, Module(ht), hs, frozenset("@" + n for n in fr.modelled) if fr else frozenset(), self.heap)
        if fr:
            merged = self.environment(merged, cfg, fr, d)
        b.merged, b.harness = d / "merged.ll", d / "harness.slice.ll"
        b.merged.write_text(merged)
        b.harness.write_text(alone)
        return b

    def built(self, cfg):
        return self.once(self._built, cfg, lambda: self.build(self.srcs, cfg, workdir(self.name, "build", *cfg.parts))).get()

    # ------------------------------------------------------------ proving
    def cryptol(self, home, cfg):
        return cryptol_env(home, [self.prep(cfg)[2], *self.path])

    def check_spec(self, cfg):
        """Load the specification once, so that a mistake in it is reported once and as such."""

        def go():
            d = self.prep(cfg)[2]
            if self.dbc:
                return True
            (d / "spec.icry").write_text(f":load {self.spec}\n")
            rc, log = run([SAW_BIN / "cryptol", "-e", "-b", "spec.icry"], cwd=d, env=self.cryptol(d, cfg))
            if rc or "[error]" in log or "Parse error" in log:
                log = log.replace(str(self.dir) + "/", "")
                raise Fail(
                    "the specification does not load: " + "\n".join(l for l in log.splitlines() if not l.startswith("Loading"))[:900]
                )
            return True

        return self.once(self._specs, cfg.source, go).get()

    def lemma_term(self, l, cfg):
        self.prep(cfg)
        return harness.forall(l["prop"], self._over[cfg.source][l["name"]]) if "over" in l else l["prop"]

    def saw(self, script, path, cfg):
        self.check_spec(cfg)
        if self.heap:
            script = script.replace("enable_experimental;", "enable_experimental; enable_lax_pointer_ordering;", 1)  # see pointer_order()
        path.write_text(script)
        return run([SAW_BIN / "saw", path], env=self.cryptol(path.parent, cfg), cwd=path.parent)

    def script(self, i, cfg, b, bc, vacuity, poison):
        c = self.contracts[i]
        if self.raw:
            return raw.saw_script({"dir": self.dir, "spec": self.spec}, c, bc, vacuity, poison)
        return typed_script(self, c, self.prep(cfg)[1][i], bc, vacuity, poison, b.arbitrary, b.state)

    def verify(self, i, cfg, b, d, vacuity=True):
        """-> (proved, how, log). Strict first; arbitrary-value encoding only for a poison failure."""
        c = self.contracts[i]
        needs = vacuity and (self.prep(cfg)[1][i].needs if self.dbc else c.get("requires") or c.get("pre"))
        return self.attempt(f"c{i}", b, d, cfg, lambda bc, poison: self.script(i, cfg, b, bc, vacuity, poison), needs)

    def attempt(self, stem, b, d, cfg, script, needs):
        if self.heap and self.srcs:  # what the gate refuses there may not end
            self.gate_source(cfg)
        leg = d / f"{stem}.ll"
        text = unnamed(b.merged.read_text())
        text = unused_phi_poison(text)
        leg.write_text(legalize(pointer_order(named_release(single_threaded(text))) if self.heap else text))
        rc, log = self.saw(script(assemble(leg, d / f"{stem}.bc"), ()), d / f"{stem}.saw", cfg)
        how = "proved"
        if "requires support for unbounded integers" in log:  # which of several arrays is meant is an integer to SAW
            integers = script
            script = lambda bc, poison: integers(bc, poison).replace(f"contract {self.solver};", "contract yices;")
            rc, log = self.saw(script(d / f"{stem}.bc", ()), d / f"{stem}.saw", cfg)
        if "SOUND-PROVED" not in log and "Poison value created" in log:
            text, widths = arbitrary_poison(leg.read_text())
            if widths:
                arb = d / f"{stem}.arb.ll"
                arb.write_text(text)
                rc, log = self.saw(script(assemble(arb, d / f"{stem}.arb.bc"), widths), d / f"{stem}.arb.saw", cfg)
                how = "proved for every value of speculated overflow"
        (d / f"{stem}.log").write_text(log)
        met = "SOUND-NONVACUOUS" in log or (
            self.dbc and "sound_broken_" in log.split("SOUND-PROVED")[-2 if log.count("SOUND-PROVED") > 1 else -1]
        )
        return rc == 0 and "SOUND-PROVED" in log and (not needs or met), how, log

    def proof(self, i, cfg):
        """The proof of one contract in one configuration, run once however many tasks need it."""

        def go():
            b = self.built(cfg)
            return self.verify(i, cfg, b, b.dir)

        return self.once(self._proofs, (i, cfg), go).get()

    def explain(self, i, cfg, log):
        """A failed proof, in terms of the Swift parameters."""
        if self.dbc:
            return self.explain_swift(self.prep(cfg)[1][i], cfg, log)
        if "Counterexample" not in log or self.raw:
            return log[-900:]
        h = self.prep(cfg)[1][i]
        leaf = {l.var: l for l in h.inp.leaves + h.out.leaves}
        what = re.search(r"Subgoal failed:.*\n((?:.*\n)*?)Goal size", log)
        L = [f"{h.fn.name} breaks its contract in {cfg}: " + (" ".join(what.group(1).split())[:200] if what else "")]
        for m in re.finditer(r"^  ([io]\d+): (.*)$", log.split("Counterexample", 1)[1], re.M):
            if l := leaf.get(m.group(1)):
                v = m.group(2)
                if l.cases and v.isdigit():
                    v = l.cases[min(int(v), len(l.cases) - 1)]
                L.append(f"  {l.path} = {v}")
        return "\n".join(L) + "\n  (inputs not listed do not matter)"

    def explain_swift(self, h, cfg, log):
        why = dbc.reason(h, log)
        if not why:
            return f"VACUOUS: no input satisfies the precondition of {h.fn.name}" if "SOUND-PROVED" in log else log[-900:]
        L = [f"{h.fn.name} in {cfg}{' (checked)' if h.checked else ''}: {why}"]
        leaf = {l.var: l for l in h.inp.leaves}

        def num(l, v):
            return str(v - (1 << l.bits) if l.signed and v >> (l.bits - 1) else v)

        for m in re.finditer(r"^  (i\d+): (.*)$", log.split("Counterexample", 1)[-1], re.M):
            if l := leaf.get(m.group(1)):
                L.append(
                    f"  {l.path} = "
                    + (
                        l.cases[min(int(m.group(2)), len(l.cases) - 1)]
                        if l.cases
                        else re.sub(r"\d+", lambda x: num(l, int(x[0])), m.group(2))
                    )
                )
        L += [f"  the environment gives {m[1]}" for m in re.finditer(r"^  arbitrary: (.*)$", log.split("Counterexample", 1)[-1], re.M)]
        return "\n".join(L) + ("\n  (inputs not listed do not matter)" if len(L) > 1 else "\n  for every input")


def raise_(e):
    raise e


def broken(mod):
    return {n for n in mod.decls if re.fullmatch(r"@sound_broken_\d+", n)}


class Built:
    def __init__(self, d, slice_, funcs, merged, harness_):
        self.dir, self.slice, self.funcs, self.merged, self.harness = d, slice_, funcs, merged, harness_

    @property
    def arbitrary(self):
        return "@sound_arbitrary(" in self.merged.read_text()

    @property
    def state(self):
        """The variables of the environment"""
        return [n[1:].strip('"') for n, l in Module(self.merged.read_text()).globals.items() if STATE.search(l) and n not in HEAP_STATE]


def q(name):
    """An LLVM global name, quoted when it has to be."""
    return name if re.fullmatch(r"@[-$._A-Za-z0-9]+", name) and "$" not in name else f'@"{name[1:]}"'


def signature(line):
    return ll_sig(line), "swiftcc" in line.split("@")[0]


def tidy(t, offset, rename):
    """Module text ready to stand next to another module's"""
    t = "\n".join(l for l in t.splitlines() if "@llvm.experimental.noalias.scope.decl" not in l)
    t = re.sub(r"(, ![A-Za-z][\w.]* !\d+)+$", "", t, flags=re.M)
    t = re.sub(r"^(define .*?|@.*?),? comdat(?:\(\$[^)]*\))?(?= \{$|,|$)", r"\1", t, flags=re.M)
    t = re.sub(r"(?<=[ )])#(\d+)", lambda m: f"#{int(m.group(1)) + offset}", t)
    return re.sub(NAME, rename, t)


def join(core, em):
    """The core slice joined to the models, in em, of the functions it declares and em defines"""
    decls = Module(core).decls
    used = [n for n in decls if n in em.funcs]
    for n in used:
        a, b = signature(decls[n]), signature(em.funcs[n].splitlines()[0])
        if a != b:
            raise Fail(
                f"the model of {n[1:]} has another signature or calling convention: {b} instead of {a} (@_cdecl is a C function, @_silgen_name a Swift one)"
            )
    keep = em.reach(used)
    gate_ir(em, keep, allow=broken(em) | {"@sound_arbitrary"}, state=True)
    own = {n for n in keep if (n in em.funcs or n in em.globals) and n not in used}
    clean = lambda t: tidy(t, 200000, lambda m: '@"sound.e.' + m[0][1:].strip('"') + '"' if m[0] in own else m[0])
    have = {l.split(" = ")[0]: l for l in core.splitlines() if l.startswith("%")}
    for l in em.other:
        if l.startswith("%") and have.get(k := l.split(" = ")[0], l) != l:
            raise Fail(f"{k} is laid out differently in the environment")
    head = [l for l in em.other if l.startswith("%") and l.split(" = ")[0] not in have] + [
        clean(l) for l in em.other if l.startswith("attributes ")
    ]
    body = [clean(t) for table in (em.globals, em.funcs) for n, t in table.items() if n in keep]
    rest = [clean(em.decls[n]) for n in em.decls if n in keep and n not in decls and "noalias.scope" not in n]
    kept = [l for l in core.splitlines() if not (l.startswith("declare ") and any(n in Module.refs(l) for n in used))]
    return "\n".join(kept + head + body + rest) + "\n"


def merge(core, core_mod, hm, hs, modelled=frozenset(), heap=False):
    """The harness slice joined to the core slice. Core text is copied verbatim. -> (merged, harness alone)"""
    entries = ["@" + n for h in hs for n in ([h.entry, h.vacuity] if isinstance(h, dbc.Harness) else [h.entry])]
    keep = hm.reach(entries)
    # The harness declares every core function as a Swift one. A C entry point is called as such.
    native = [h.core for h in hs if "swiftcc" not in core_mod.funcs[q("@" + h.fn.symbol)].splitlines()[0].split("@")[0]]
    if native:
        c = re.compile(r"swiftcc (?=.*@(?:" + "|".join(native) + r")\()")
        hm.funcs = {n: c.sub("", t) for n, t in hm.funcs.items()}
        hm.decls = {n: c.sub("", t) for n, t in hm.decls.items()}
    cores = {"@" + h.core: q("@" + h.fn.symbol) for h in hs}
    gate_ir(hm, keep, allow=set(cores) | broken(hm) | modelled, heap=heap)
    for a, b in cores.items():
        if a in hm.decls and ll_sig(hm.decls[a]) != ll_sig(core_mod.funcs[b].splitlines()[0]):
            raise Fail(f"{b}: the harness calls it with another ABI: {ll_sig(hm.decls[a])} vs {ll_sig(core_mod.funcs[b].splitlines()[0])}")

    def rename(m):
        n = m.group(0)
        if n in cores:
            return cores[n]
        if n in entries or n in hm.decls:
            return n
        return '@"sound.h.' + n[1:].strip('"') + '"'

    clean = lambda t: tidy(t, 100000, rename)

    have = {l.split(" = ")[0]: l for l in core.splitlines() if l.startswith("%")}
    head = [l for l in core.splitlines() if l.startswith("target ")]
    types, attrs = [], []
    for l in hm.other:
        if l.startswith("%"):
            k = l.split(" = ")[0]
            if have.get(k, l) != l:
                raise Fail(f"{k} is laid out differently in the harness")
            types.append(l)
        elif l.startswith("attributes "):
            attrs.append(clean(l))
    body = [clean(hm.globals[n]) for n in hm.globals if n in keep] + [clean(hm.funcs[n]) for n in hm.funcs if n in keep]
    decls = {n: clean(hm.decls[n]) for n in hm.decls if n in keep and "noalias.scope" not in n}
    core_decls = set(Module(core).decls)
    merged = (
        core
        + "\n".join(
            [l for l in types if l.split(" = ")[0] not in have]
            + attrs
            + body
            + [d for n, d in decls.items() if n not in cores and n not in core_decls]
        )
        + "\n"
    )
    return merged, "\n".join(head + types + attrs + body + list(decls.values())) + "\n"


def statement(c, h):
    """-> (precondition, postcondition) as Cryptol expressions over the leaves"""
    if isinstance(h, dbc.Harness):
        return None, "(o0 == 1) || (o0 == 2)"  # it ran to the end: nothing broken, no trap
    ins, outs = h.args()
    a = " ".join(f"({x})" for x in ins)
    req = f"{c['requires']} {a}" if c.get("requires") else None
    if "ensures" in c:
        return req, f"{c['ensures']} {a} " + " ".join(f"({x})" for x in outs)
    return req, f"({c['spec']} {a}) == " + (outs[0] if len(outs) == 1 else "(" + ", ".join(outs) + ")")


def typed_script(u, c, h, bc, vacuity, poison, arbitrary=False, state=()):
    def buffer(b):
        """-> (LLVM struct type covering the buffer, [(leaf, element index)])"""
        parts, at, idx = [], 0, []
        for l in b.leaves:
            if l.off > at:
                parts.append(f"llvm_array {l.off - at} (llvm_int 8)")
            idx.append((l, len(parts)))
            parts.append(ty(l))
            at = l.off + l.size
        if b.size > at:
            parts.append(f"llvm_array {b.size - at} (llvm_int 8)")
        return "(llvm_struct_type [" + ", ".join(parts) + "])", idx

    def ty(l):
        return f"llvm_array {l.n} (llvm_int {l.bits})" if l.n else f"llvm_int {l.bits}"

    def bind(p, idx):
        return [
            s
            for l, k in idx
            for s in (f'  {l.var} <- llvm_fresh_var "{l.var}" ({ty(l)});', f"  llvm_points_to (llvm_elem {p} {k}) (llvm_term {l.var});")
        ]

    ti, ii = buffer(h.inp)
    to, oi = buffer(h.out)
    req, ens = statement(c, h)
    L = [
        "enable_experimental;",
        *([] if u.dbc else [f'import "{u.spec}";', 'import "Types.cry";']),
        PATHS,
        f'm <- llvm_load_module "{bc}";',
        "let contract = do {",
        f"  ip <- llvm_alloc_readonly_aligned 16 {ti};",
        *bind("ip", ii),
        f"  op <- llvm_alloc_aligned 16 {to};",
    ]
    for n in state:
        L += [f'  llvm_alloc_global "{n}";', f'  llvm_points_to (llvm_global "{n}") (llvm_global_initializer "{n}");']
    if req:
        L.append(f"  llvm_precond {{{{ {req} }}}};")
    L += ["  llvm_execute_func [ip, op];", *bind("op", oi), f"  llvm_postcond {{{{ {ens} }}}};", "};"]
    if vacuity and req:
        sig = " ".join(f"({l.var} : {f'[{l.n}]' if l.n else ''}[{l.bits}])" for l in h.inp.leaves)
        L += [
            f"r <- sat z3 {{{{ \\{sig} -> {req} }}}};",
            'caseSatResult r (fail "VACUOUS precondition") (\\_ -> print "SOUND-NONVACUOUS");',
        ]
    for w in poison:
        L.append(
            f'p{w} <- llvm_unsafe_assume_spec m "sound_poison_i{w}" do {{ llvm_execute_func []; v <- llvm_fresh_var "poison" (llvm_int {w}); llvm_return (llvm_term v); }};'
        )
    if arbitrary:
        L.append(
            'env <- llvm_unsafe_assume_spec m "sound_arbitrary" do { llvm_execute_func []; v <- llvm_fresh_var "arbitrary" (llvm_int 64); llvm_return (llvm_term v); };'
        )
    L.append(
        f'llvm_verify m "{h.entry}" [{", ".join([f"p{w}" for w in poison] + ["env"] * arbitrary)}] true contract {c.get("solver", u.solver)};'
    )
    if vacuity and u.dbc and h.needs:  # some input must get past the precondition
        L += ['print "SOUND-PROVED";', f'fails (llvm_verify m "{h.vacuity}" [] true contract {c.get("solver", u.solver)});']
    return "\n".join(L + ['print "SOUND-PROVED";']) + "\n"
