# Benchmarks

Verified programs from other tools' suites, ported to Swift. They test `sound` against code and
specifications that were not written for it.

| Unit | From | What |
|---|---|---|
| `saw-basics` | SAW: `intTests/test_intro_examples`, `exercises/functional-correctness` | find-first-set three ways, population count three ways, xor swap, a point, a 128-bit increment |
| `saw-salsa20` | SAW: `exercises/functional-correctness/salsa20` | the Salsa20 core, all 20 rounds of a 64-byte block |
| `saw-zuc` | SAW: `examples/zuc` | the steps of the ZUC 1.5 stream cipher, and that one step has no IV collision |
| `acsl-search` | ACSL by Example: `Nonmutating`, `MinMax`, `BinarySearch` | find, count, mismatch, search, maximum, three bisections |
| `acsl-sorting` | ACSL by Example: `Mutating`, `Sorting`, `Heap` | reverse, rotate, two sorts, two heap operations |
| `stainless-valid` | Stainless: `verification/valid` | bit tricks, means, shifts, a small packed float |
| `stainless-state` | Stainless: `imperative/valid`, `verification/valid` | `old`, a buffer with an invariant, searches, a state machine |
| `stainless-invalid` | Stainless: `verification/invalid`, `imperative/invalid` | 27 functions that must be refuted for the right reason, and 11 that are correct |
| `acsl-containers` | ACSL by Example: `Stack`, `Queue` | a stack with its axioms, and a queue that wraps |

**Specifications.** The Cryptol files in `upstream/` are SAW's own; only `ZUC.cry` was changed, by
adding a module line. The ACSL contracts are translated to Cryptol by hand, so a mistake there is ours.
The Stainless units have their contracts in Swift, carried over from Scala.

**Bugs that came with the suites** are mutants here, and are refuted: SAW's `ffs_bug` (one wrong
answer in 2^32 inputs), its `xor-swap-bug`, and version 1.4 of ZUC, whose flaw let two IVs collide.
The other mutants are ours.

**Differences from the originals**

- ACSL's proofs hold for arrays of any length. These hold for the capacity in the code: 8 for
  searching (6 in `search`), 4 for sorting and heaps, 6 for containers.
- C pointers became `inout` parameters and `InlineArray`; C globals became a struct.
- Scala's unbounded integers became fixed-width ones, recursion became loops, and `Array` became an
  `InlineArray` of 8. Scala's `Int` wraps: Swift's traps, so the absence of overflow is proved as well,
  except where a program needs wrapping and uses `&+`. `ShiftBeyondWidth` is false in Scala and with
  Swift's `&<<`, but true with `<<`; both are here.
- Of Stainless's hundreds of programs, these are ones over finite data. Most of the others are about lists,
  functions as values, or Scala itself.
- Not ported: Salsa20 encryption of a message, ZUC's F, work mode, 32-round initialisation and
  keystream, and SAW's ECDSA, SHA-512 and Java examples; the other ACSL algorithms.
- SAW's `ZUC_initModeC`, that two definitions of a ZUC step are equal, is not proved here.

**Sources and licences.** SAW: github.com/GaloisInc/saw-script at `15c6a2ac9396`, BSD-3-Clause,
© Galois, Inc. ACSL by Example: github.com/fraunhoferfokus/acsl-by-example at `96308ba5c541`, MIT,
© Fraunhofer FOKUS.
Stainless: github.com/epfl-lara/stainless at `4bddd773af7e`, Apache-2.0, © 2009-2021 EPFL, Lausanne. Full texts are in `licenses/`.
