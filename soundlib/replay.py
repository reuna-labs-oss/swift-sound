"""An independent check of what the proofs assume.

KLEE enumerates paths of the proved IR and gives one input per path. Those inputs, and seeded
variations, run through the machine code swiftc emitted: the Embedded ELF object on Linux/arm64
and the standard Mach-O object on this Mac. Cryptol judges every output with the same contract
the proof used. This is testing, not proof: it covers SAW's reading of LLVM IR and LLVM's code
generation, which the proofs trust.
"""

import os
import random
import re
import struct
import subprocess

from . import dbc
from .common import LOCK, SAW_BIN, SLOTS, SWIFT_BIN, Fail, Skip, run, slot, workdir
from .ir import REG
from .swift import sdk, swiftc
from .tasks import main_cfg, mutate
from .unit import statement

KLEE_SECONDS = int(os.environ.get("SOUND_KLEE_SECONDS", "25"))
CAP = 400  # inputs judged per contract


def klee_ll(h, body):
    """Textual downgrade LLVM 21 -> 18. It only removes facts (flags, attributes, metadata) that
    KLEE's LLVM cannot parse; it never adds one."""
    for a, b in (
        (r" range\(i\d+ -?\d+, -?\d+\)", ""),
        (r" captures\([^)]*\)", ""),
        (r" initializes\(\(.*?\)\)", ""),
        (r"trunc (nuw |nsw )+", "trunc "),
        (r"getelementptr inbounds nuw", "getelementptr inbounds"),
        (r"getelementptr nuw", "getelementptr"),
        (r"icmp samesign", "icmp"),
    ):
        body = re.sub(a, b, body)
    body = re.sub(r"(, ![A-Za-z][\w.]* !\d+)+$", "", body, flags=re.M)
    body = re.sub(r"^(target |!\d+ = ).*\n", "", body, flags=re.M)
    body = re.sub(r"^attributes #(\d+) = .*$", r"attributes #\1 = { nounwind }", body, flags=re.M)

    # KLEE 3.3 gives <N x i1> -> iN the wrong width. Element 0 is bit 0 on these targets.
    def bits(m):
        r, n, v = m.group(1), int(m.group(2)), m.group(3)
        x = "%sound.v" + r[1:].strip('"')
        L = [f"  {x}.a0 = add i{n} 0, 0"]
        for i in range(n):
            L += [
                f"  {x}.e{i} = extractelement <{n} x i1> {v}, i32 {i}",
                f"  {x}.z{i} = zext i1 {x}.e{i} to i{n}",
                f"  {x}.s{i} = shl i{n} {x}.z{i}, {i}",
                f"  {x}.a{i + 1} = or i{n} {x}.a{i}, {x}.s{i}",
            ]
        return "\n".join(L + [f"  {r} = or i{n} {x}.a{n}, 0"])

    body = re.sub(rf"^  ({REG}) = bitcast <(\d+) x i1> (\S+) to i\2$", bits, body, flags=re.M)
    cc = "swiftcc " if re.search(rf"^define .*swiftcc .*@{h.entry}\(", body, re.M) else ""
    return (
        "\n".join(
            [
                'target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"',
                'target triple = "x86_64-unknown-linux-gnu"',
                body,
                '@sound.name = private constant [3 x i8] c"in\\00"',
                "declare void @klee_make_symbolic(ptr, i64, ptr)",
                "define i32 @main() {",
                f"  %in = alloca [{h.inp.size} x i8], align 16",
                f"  %out = alloca [{h.out.size} x i8], align 16",
                f"  call void @klee_make_symbolic(ptr %in, i64 {h.inp.size}, ptr @sound.name)",
                f"  call {cc}void @{h.entry}(ptr %in, ptr %out)",
                "  ret i32 0",
                "}",
            ]
        )
        + "\n"
    )


def ktest(b):
    p = 5

    def u():
        nonlocal p
        v = struct.unpack_from(">I", b, p)[0]
        p += 4
        return v

    if b[:5] != b"KTEST":
        raise Fail("not a ktest file")
    u()
    for _ in range(u()):
        n = u()
        p += n
    u()
    u()
    if u() != 1:
        raise Fail("ktest: expected one object")
    n = u()
    p += n
    n = u()
    return b[p : p + n]


# One process per object: fixed-size records on stdin, fixed-size records on stdout.
LOOP = """extern long sound_read(void *, unsigned long), sound_write(const void *, unsigned long);
__attribute__((swiftcall)) void ENTRY(void *, void *);
static _Alignas(16) unsigned char in[ISZ], out[OSZ];
int sound_main(void) {
  for (;;) {
    unsigned long n = 0;
    while (n < sizeof in) { long r = sound_read(in + n, sizeof in - n); if (r <= 0) return n ? 3 : 0; n += r; }
    for (unsigned long i = 0; i < sizeof out; i++) ((volatile unsigned char *)out)[i] = 0xa5;
    ENTRY(in, out);
    for (unsigned long w = 0; w < sizeof out;) { long r = sound_write(out + w, sizeof out - w); if (r <= 0) return 4; w += r; }
  }
}
"""
MAC = "#include <unistd.h>\nlong sound_read(void*b,unsigned long n){return read(0,b,n);} long sound_write(const void*b,unsigned long n){return write(1,b,n);}\nint sound_main(void); int main(void){return sound_main();}\n"
LINUX = """static long sys(long n,long a,long b,long c){register long x8 __asm__("x8")=n,x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c;
__asm__ volatile("svc 0":"+r"(x0):"r"(x8),"r"(x1),"r"(x2):"memory");return x0;}
long sound_read(void*b,unsigned long n){return sys(63,0,(long)b,n);} long sound_write(const void*b,unsigned long n){return sys(64,1,(long)b,n);}
void*memcpy(void*d,const void*s,unsigned long n){volatile unsigned char*a=d;const unsigned char*b=s;while(n--)*a++=*b++;return d;}
int sound_main(void); void _start(void){sys(93,sound_main(),0,0);for(;;);}
"""


def stops(har):
    """A broken contract ends the process, which fails the replay."""
    return "".join(f"void {n}(void) {{ __builtin_trap(); }}\n" for n in sorted(set(re.findall(r"\bsound_broken_\d+\b", har))))


def native(u, h, cfg, d, srcs):
    """The object swiftc ships, linked to the harness and a driver. -> argv"""
    emb = cfg.mode == "embedded"
    swiftc(srcs, cfg, "-c", d / "swift.o", u.fl(cfg), u.module)
    tgt = "aarch64-linux-gnu" if emb else cfg.triple
    har = u.built(cfg).harness.read_text()
    (d / "harness.ll").write_text(har)
    (d / "loop.c").write_text(stops(har) + LOOP.replace("ENTRY", h.entry).replace("ISZ", str(h.inp.size)).replace("OSZ", str(h.out.size)))
    (d / "os.c").write_text(LINUX if emb else MAC)
    base = ["-O1", *(["-ffreestanding", "-fno-builtin", "-fno-stack-protector"] if emb else ["-isysroot", sdk()])]
    for f, t in (("harness.ll", cfg.triple), ("loop.c", tgt), ("os.c", tgt)):
        rc, log = run([SWIFT_BIN / "clang", "-target", t, *base, "-c", d / f, "-o", d / (f + ".o")])
        if rc:
            raise Fail(f"{f}: {log[-300:]}")
    objs = [d / "swift.o", d / "harness.ll.o", d / "loop.c.o", d / "os.c.o"]
    if emb:
        # Embedded Swift's allocator stubs share the core's section and want posix_memalign and
        # friends. They stay unresolved (null): the gate shows the core never calls them, and if
        # it did, the run would crash and fail.
        rc, log = run([SWIFT_BIN / "ld.lld", "-static", "--unresolved-symbols=ignore-all", "-e", "_start", *objs, "-o", d / "run"])
        argv = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--network",
            "none",
            "--platform",
            "linux/arm64",
            "-v",
            f"{d}:/w:ro",
            LOCK["klee"]["arm64_runner"],
            "timeout",
            "-s",
            "KILL",
            "110",
            "/w/run",
        ]
    else:
        if u.dbc:
            objs.append(dbc.library(cfg) / "Sound.o")  # a type with an invariant refers to the protocol
        rc, log = run([SWIFT_BIN / "swiftc", "-sdk", sdk(), "-target", tgt, *objs, "-o", d / "run"])
        argv = [d / "run"]
    if rc:
        raise Fail("link: " + log[-400:])
    return [str(a) for a in argv]


def lit(b, l):
    k = l.bits // 8
    xs = [str(int.from_bytes(b[l.off + i * k : l.off + (i + 1) * k], "little")) for i in range(l.n or 1)]
    return "[" + ",".join(xs) + "]" if l.n else xs[0]


def cryptol(u, cfg, d, ls, rows, body, ask):
    """Evaluate `body`, a predicate over the leaves, on concrete rows. -> the last line printed"""
    ty = "(" + ", ".join(f"{f'[{l.n}]' if l.n else ''}[{l.bits}]" for l in ls) + ")"
    pat = "(" + ", ".join(l.var for l in ls) + ")"
    (d / "Main.cry").write_text(
        "\n".join(
            [
                "module Main where",
                f"import {u.spec.stem}",
                "import Types",
                f"sound_ok : {ty} -> Bit",
                f"sound_ok {pat} = {body}",
                f"sound_rows : [{len(rows)}]{ty}",
                "sound_rows = [" + ",\n  ".join(rows) + "]",
            ]
        )
        + "\n"
    )
    (d / "go.icry").write_text(f":load Main.cry\n:set base=2\n{ask}\n")
    rc, log = run([SAW_BIN / "cryptol", "-b", "go.icry"], cwd=d, env=u.cryptol(d, cfg))
    last = (log.strip().splitlines() or [""])[-1]
    if rc or not re.fullmatch(r"True|False|0b[01]+", last):
        raise Fail("cryptol: " + log[-600:])
    return last


def row(ls, b):
    return [lit(b, l) for l in ls]


def within(u, c, h, cfg, vec, d):
    """The inputs that satisfy the precondition. The others promise nothing: the code may even trap."""
    req, _ = statement(c, h)
    if not req or not vec:
        return vec
    d.mkdir(exist_ok=True)
    ls = h.inp.leaves
    got = cryptol(u, cfg, d, ls, ["(" + ",".join(row(ls, v)) + ")" for v in vec], req, "[ sound_ok r | r <- sound_rows ]")
    if len(got) != 2 + len(vec):
        raise Fail("cryptol: unexpected answer " + got[:80])
    return [v for v, g in zip(vec, got[2:], strict=True) if g == "1"]


def models(u, c, h, cfg, d):
    """Inputs that satisfy the precondition, from the solver. KLEE does not know it, and a random
    input rarely meets one like "is sorted"."""
    ls, req = h.inp.leaves, statement(c, h)[0]
    d.mkdir(exist_ok=True)
    row1 = "(" + ",".join(row(ls, bytes(h.inp.size))) + ")"
    cryptol(u, cfg, d, ls, [row1], req, "True")  # writes Main.cry and checks that it loads
    (d / "sat.icry").write_text(":load Main.cry\n:set base=10\n:set satNum=40\n:sat sound_ok\n")
    rc, log = run([SAW_BIN / "cryptol", "-b", "sat.icry"], cwd=d, env=u.cryptol(d, cfg))
    if rc:
        raise Fail("cryptol, looking for inputs: " + log[-400:])
    out = []
    for m in re.finditer(r"sound_ok\s+(.*?)\s=\sTrue", log, re.S):
        nums, b, at = re.findall(r"\d+", m.group(1)), bytearray(h.inp.size), 0
        if len(nums) != sum(l.n or 1 for l in ls):
            raise Fail("cryptol: cannot read the model " + m.group(1)[:200])
        for l in ls:
            for i in range(l.n or 1):
                k = l.bits // 8
                b[l.off + i * k : l.off + (i + 1) * k] = int(nums[at]).to_bytes(k, "little")
                at += 1
        out.append(bytes(b))
    if not out:
        raise Fail("cryptol found no input that satisfies the precondition: " + log[-300:])
    return out


def judge(u, c, h, cfg, pairs, d):
    """Fail if the contract rejects any (input, output)."""
    rows = ["(" + ",".join(row(h.inp.leaves, i) + row(h.out.leaves, o)) + ")" for i, o in pairs]
    if cryptol(u, cfg, d, h.inp.leaves + h.out.leaves, rows, statement(c, h)[1], "and [ sound_ok r | r <- sound_rows ]") != "True":
        raise Fail("the contract rejects an output of the compiled code")


def vary(rng, h, seed):
    """A neighbour of an input: another case, a value next to another field's, or a random byte."""
    v = bytearray(seed)
    l = rng.choice(h.inp.leaves)
    k, w = l.bits // 8, rng.randrange(l.n or 1)
    at = l.off + w * k
    if l.cases:
        v[at] = rng.randrange(len(l.cases))
    elif (peers := [p for p in h.inp.leaves if p.bits == l.bits and not p.cases]) and rng.random() < 0.7:
        p = rng.choice(peers)
        o = p.off + rng.randrange(p.n or 1) * k
        x = int.from_bytes(v[o : o + k], "little") if rng.random() < 0.8 else 0
        v[at : at + k] = ((x + rng.choice((-1, 0, 0, 1))) % (1 << l.bits)).to_bytes(k, "little")
    else:
        v[at + rng.randrange(k)] = rng.randrange(256)
    return bytes(v)


def execute(argv, vec, osz):
    with slot():
        p = subprocess.run(argv, input=b"".join(vec), capture_output=True, timeout=120, check=False)
    if p.returncode or len(p.stdout) != osz * len(vec):
        raise Fail(
            f"the compiled code crashed (exit {p.returncode} after {len(p.stdout) // osz} of {len(vec)} inputs) {p.stderr[-200:].decode(errors='replace')}"
        )
    return [(v, p.stdout[i * osz : (i + 1) * osz]) for i, v in enumerate(vec)]


def tasks(us, sel):
    jobs, skips, base = [], [], workdir("replay")
    for u in us:
        if u.models or u.heap or not u.contracts:

            def why(u=u):
                raise Skip(
                    f"{u.name}: "
                    + (
                        "the functions it calls exist only as models here"
                        if u.models
                        else "the runner has no allocator"
                        if u.heap
                        else "it has no public function to run"
                    )
                )

            skips.append((f"replay/{u.name}", why))
            continue
        cfg = main_cfg(u, sel)
        if not cfg:
            continue
        for i, h in enumerate(u.prep(cfg)[1]):
            if u.cname(u.contracts[i]) in u.refute:
                continue
            d = workdir("replay", u.name, f"c{i}")
            (d / "k.ll").write_text(klee_ll(h, u.built(cfg).merged.read_text()))
            jobs.append((u, i, h, cfg, d))
    if not jobs:
        return skips
    # One container, a few explorations at a time. STP, the default solver, aborts on some queries.
    script = (
        "cd /w && ls -d */*/ | xargs -P%d -I{} sh -c 'mkdir -p /tmp/o/{} && /tmp/llvm-180-install_O_D_A/bin/llvm-as {}/k.ll -o /tmp/o/{}/k.bc 2>{}/as.log && "
        f"klee --solver-backend=z3 --emit-all-errors --output-dir=/tmp/o/{{}}/out --max-time={KLEE_SECONDS}s --max-memory=2000 /tmp/o/{{}}/k.bc >{{}}/klee.log 2>&1; "
        "mkdir -p {}/t; cp /tmp/o/{}/out/*.ktest /tmp/o/{}/out/*.err {}/t/ 2>/dev/null; true'"
    ).replace("%d", str(SLOTS), 1)
    rc, log = run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--platform",
            "linux/amd64",
            "--cpus",
            str(SLOTS),
            "--memory",
            "8g",
            "--ulimit",
            "stack=-1",
            "--user",
            "0",
            "-v",
            f"{base}:/w",
            LOCK["klee"]["image"],
            "timeout",
            "-s",
            "KILL",
            "570",
            "bash",
            "-c",
            script,
        ],
        timeout=600,
    )  # the container ends itself: killing the client would not
    if rc:
        raise Fail("klee container: " + log[-500:])
    return [
        (f"replay/{u.name}/{u.cname(u.contracts[i])}", lambda u=u, i=i, h=h, cfg=cfg, d=d: one(u, i, h, cfg, d, sel))
        for u, i, h, cfg, d in jobs
    ] + skips


def replay_swift(u, c, h, cfg, d, sel, vec, whole, paths, rng):
    """Contracts in Swift judge themselves: the harness runs with the machine code. An input outside
    the precondition stops before the call (verdict 2), so KLEE has found inputs on both sides."""
    vec = vec[: CAP // 2]
    if h.inp.leaves:  # a function without parameters has one input
        vec += [vary(rng, h, rng.choice(vec)) for _ in range(CAP - len(vec))]
    cfgs, n = [x for x in u.configs(*sel) if x.arch == "arm64" and x.opt == cfg.opt], 0
    if not cfgs:
        raise Skip("compiled code can only be run for arm64 here")

    def run_all(x, dd, srcs):
        out = [o[0] for _, o in execute(native(u, h, x, dd, srcs), vec, h.out.size)]
        if set(out) - {1, 2}:
            raise Fail(f"the harness returned {set(out)}")
        return out.count(1)

    for x in cfgs:
        dd = d / "-".join(x.source)
        dd.mkdir()
        n = run_all(x, dd, u.srcs)
        if not n:
            raise Fail("no input satisfies the precondition")
    muts, missed = [m for m in u.mutants if m["kills"] == c["function"]], []
    for m in muts:
        dd = d / f"mutant-{m['name']}"
        dd.mkdir()
        try:
            run_all(cfgs[-1], dd, mutate(u.srcs, m, dd))
            missed.append(m["name"])
        except Fail:
            pass
    ctl = f"; notices {len(muts) - len(missed)}/{len(muts)} mutants" + (f" (misses {', '.join(missed)})" if missed else "") if muts else ""
    return f"{whole} ({paths}); {n} of {len(vec)} inputs satisfy the precondition and agree in {' and '.join(x.mode for x in cfgs)}{ctl}"


def one(u, i, h, cfg, d, sel):
    c = u.contracts[i]
    klog = (d / "klee.log").read_text() if (d / "klee.log").exists() else (d / "as.log").read_text()
    m, errs = re.search(r"completed paths = (\d+)", klog), sorted(d.glob("t/*.err"))
    if not m:
        raise Fail("klee: " + klog[-500:])
    # KLEE knows nothing of the precondition, so an error counts only for an input that satisfies it.
    bad = [ktest((d / "t" / (e.name.split(".")[0] + ".ktest")).read_bytes()) for e in errs]
    if within(u, c, h, cfg, bad, d / "errors"):
        raise Fail("klee: " + errs[0].read_text()[:400])
    paths, part = int(m.group(1)), int((re.search(r"partially completed paths = (\d+)", klog) or [0, 0])[1]) - len(errs)
    whole = "every path" if part == 0 and "HaltTimer" not in klog else f"a sample of paths, {part} unfinished"
    vec = [ktest(p.read_bytes()) for p in sorted(d.glob("t/*.ktest"))]
    if not vec:
        raise Fail("no inputs")
    rng = random.Random(1)  # noqa: S311  variations of test inputs, the same in every run
    rng.shuffle(vec)
    if u.dbc:
        return replay_swift(u, c, h, cfg, d, sel, vec, whole, paths, rng)
    good = within(u, c, h, cfg, vec[: CAP // 2], d / "within")
    if statement(c, h)[0]:
        good += models(u, c, h, cfg, d / "models")
    # Vary only inputs that satisfy the precondition, and keep the variations that still do.
    for _ in range(8):
        if len(good) >= CAP:
            break
        good += within(u, c, h, cfg, [vary(rng, h, rng.choice(good)) for _ in range(CAP)], d / "within")
    vec = good[:CAP]
    if len(vec) < 100:
        raise Fail(f"only {len(vec)} inputs satisfy the precondition")
    cfgs = [x for x in u.configs(*sel) if x.arch == "arm64" and x.opt == cfg.opt]
    if not cfgs:
        raise Skip("compiled code can only be run for arm64 here")
    for x in cfgs:
        dd = d / "-".join(x.source)
        dd.mkdir()
        judge(u, c, h, x, execute(native(u, h, x, dd, u.srcs), vec, h.out.size), dd)
    # How much would this have caught by itself? Reported, not required: what it misses is what the
    # proof is for.
    muts, missed = [m for m in u.mutants if m["kills"] == u.cname(c)], []
    for m in muts:
        dd = d / f"mutant-{m['name']}"
        dd.mkdir()
        argv = native(u, h, cfgs[-1], dd, mutate(u.srcs, m, dd))
        try:
            judge(u, c, h, cfgs[-1], execute(argv, vec, h.out.size), dd)
            missed.append(m["name"])
        except Fail:
            pass
    ctl = f"; notices {len(muts) - len(missed)}/{len(muts)} mutants" + (f" (misses {', '.join(missed)})" if missed else "") if muts else ""
    return f"{whole} ({paths}); {len(vec)} inputs agree in {' and '.join(x.mode for x in cfgs)}{ctl}"
