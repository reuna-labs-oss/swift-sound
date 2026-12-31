# Plan and status (2026-12-31)

## Planned obsolescence

Reuna plans to retire Sound once we can verify the Embedded Swift code we ship through
[Midspiral’s LemmaSwift](https://github.com/midspiral/LemmaSwift). This is Reuna’s plan.
It assumes no commitment from Midspiral to integrate Sound or maintain this repository.

1. **Keep contracts portable.** Maintain [shared examples](LEMMASWIFT.md) that both tools
   can verify. Pair each with a deliberate bug and record which verifier should catch it.
2. **Offer the parts Midspiral can reuse.** Our priorities are the Embedded Swift tests,
   the conformance suite and a way to call Sound’s optimized LLVM verification independently.
   We’ll keep the two tools’ proof results separate.
3. **Check the migration on real builds.** For each target and optimization level we rely on,
   compare the proof obligations, assumptions and counterexamples. Include checks on the
   exported function and the code its clients actually call. A source proof alone leaves
   those questions open.
4. **Deprecate, then archive.** Once Reuna’s workloads have moved, publish migration notes
   with the last tested tool versions and any remaining limitations. Mark Sound deprecated
   before archiving this repository for reference.

## Decisions, and why

1. **Prove the optimized IR of the shipping configuration, never `-Onone`.** SAW 1.6 cannot run
   Swift's `-Onone` output, and nothing ships it.
2. **Two compilation modes, chosen per run.** `--mode embedded`, `standard` or `both`. The results
   file records the selection, and a unit that does not support a selected mode is listed as not checked.
3. **The runtimes are kept out of the proof, not verified.** The gate refuses any call that leaves
   the core, so no runtime function can affect a proved decision.
4. **Contracts are written on Swift types.** The compiler lowers a generated harness, so register
   layouts are nobody's job, and the same contract works for every mode and architecture.
5. **A delivery rule.** An Embedded client that imports a module gets its own re-optimized copy of
   the functions, and the proved one never runs. `@inline(never)` does not prevent it;
   `@export(interface)` does. The gate requires it and `deliver` tests it.
6. **Raw bytes become an enum only through a proved decoder.** An invalid tag is undefined behaviour.
7. **A mutant counts as killed only by a counterexample, and only if the unmodified code proves.**
8. **KLEE is the cross-check, not a prover.** SeaHorn is not used: it is built on LLVM 14, and
   Swift 6.4 emits LLVM 21.
9. **The tool knows no project.** Units are directories with a `sound.toml`, anywhere.
10. **Two ways to specify.** Cryptol for exact results and published specifications; contracts in Swift,
    after Stainless, for everything else. swiftc compiles the contracts, so there is no second
    reading of Swift to trust, and both ways share the harness, SAW and every check.
11. **Contracts are erased, so obligations are proved apart.** What ships cannot show that a caller
    meets a precondition. A second proof of the same source, with the obligations in it, does.
12. **Benchmarks come from other verifiers.** Porting them found seven faults or limits here that our
    own examples had not: constant tables, merged functions, constant pools in the comparison,
    addresses before an array, slow solver choices, too few useful replay inputs, and a name clash.

13. **The IR gate decides what is in the subset.** A closure, a generic or a protocol is allowed in the
    source, and refused if any of it is left in the IR. A list of source constructs alone was too strict
    for ordinary Embedded code.
14. **What the code calls but does not define is modelled in Swift**, with arbitrary answers, and joined to
    the IR after the core was compiled. The core never sees the model, so it cannot be optimized for it.
15. **Arrays run through the real allocator, one thread at a time.** A model of `Array` would be one more thing to
    trust. The price is an assumption, one thread. It is opt-in for that reason.
16. **Only what scales is in the subset.** A feature is added when the cost of its proofs has been measured to
    grow slowly with its bounds, and what explodes is refused with a reason, not left to a time limit. That is why
    threads and `async` are out, since interleavings multiply, and why an array may not grow in a loop.
17. **A run must not take over the machine.** Every limit is on by default, and holds for all runs together.

## Status

| Phase | State | Left to do |
|---|---|---|
| M0 a function through SAW | **done** | |
| M1 constructs and configurations | **done** for both modes on arm64; proofs also run for x86_64, and in Embedded for riscv64 and five 32-bit targets | object comparison and replay beyond arm64; standard Swift on Linux arm64 |
| M2 subset enforcement and harnesses | **done** | SwiftPM integration |
| M3 representative programs | **done**: nine units ported from SAW, ACSL by Example and Stainless (`benchmarks/`) | larger ones; a composition rule, so that a caller is proved from its callees' contracts |
| Embedded Swift | **done** (`docs/EMBEDDED.md`): targets, builds, models, existing code, arrays | `String` and classes; a contract directly on a function that takes an array; replay with models and arrays; AVR |
| Contracts in Swift | **done** (`docs/CONTRACTS.md`) | using a proved contract in place of the callee; loop invariants; the line of a trap |
| M4 reproducibility and hardening | **started**: linters and CI run (`CONTRIBUTING.md`), and the self-tests and examples pass on a second machine; code scanning and the weekly proofs start when the repository is public | a first run of the weekly proofs; an independent review of `soundlib`; a larger adversarial corpus |

## Other engineering priorities

1. Object comparison for x86_64. Today its proofs trust that swiftc's object matches the IR.
2. Contracts on functions that take or return an array, for lengths up to a stated bound.
3. Standard Swift on Linux arm64. Linux x86-64 has native standard Swift and Embedded cross-compilation.
4. A SwiftPM entry point, so that a package can be checked without listing its sources.
5. Report upstream: Swift's crash on `-emit-bc` in optimized Embedded mode; Crucible's `load i1`
   and poison-constant panics and missing `llvm.sadd.sat`, and the data layouts it cannot parse; Swift's crash on AVR; SAW's refusal of a non-`inbounds` address outside an object, and its taking all functions without a name for one; KLEE's `<N x i1>` bitcast.
