# Changelog

Nothing has been released yet. Each entry says whether a proof that passed before could have been wrong.

## Unreleased

- A previous PASS could hide a poisoned output when masking or cancellation made the
  result satisfy its contract. For example, `add nuw i8 %x, 1` followed by `and 0`
  still returns poison for 255. The arithmetic fallback now checks definedness
  separately at returns and write-only outputs. Rerun proofs reported as
  `proved for every value of speculated overflow` on earlier revisions.
- A previous PASS could miss undefined behaviour when an unused `poison` or `undef` argument
  had a `noundef` constraint. Check parameter attributes on the definition and the call before
  replacing an unused value. Recheck affected proofs.
- Check Cryptol lemmas in each selected type environment. Multi-target runs previously scheduled
  just one lemma proof and shared the last prepared types across targets.
- Add Linux x86-64 verification with the pinned Swift and SAW releases. Replay remains macOS-only.

- First version: Embedded and standard Swift, contracts in Swift or Cryptol, models of C and hardware functions, arrays in
  Embedded mode, and benchmarks from SAW, ACSL by Example and Stainless.
