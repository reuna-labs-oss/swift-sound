Fast and Furious 👎\
Swift and Sound 👍

# swift-sound

`sound` does bounded functional verification for a subset of Swift, in Embedded and standard mode.
You write ordinary Swift and say what it must do, either with contracts in the Swift code or with a
specification in Cryptol. SAW proves it for **every input**, on the optimized LLVM IR that swiftc
generates its machine code from.

**We want Sound to become obsolete.** Reuna built it to check optimized Embedded Swift today.
Thanks to [Midspiral](https://github.com/midspiral) for building
[LemmaSwift](https://github.com/midspiral/LemmaSwift). We adopted a subset of its contract
syntax so the same Swift code can be checked by both tools. We want to contribute our
verification work to LemmaSwift. Once we can move our workloads there without losing
the checks we rely on, we plan to
[deprecate Sound and archive this repository](docs/PLAN.md#planned-obsolescence).

```sh
tools/fetch-swift.sh && tools/fetch-saw.sh  # once: the pinned Swift, and SAW with its solvers
./sound init mycore                         # a new unit: Swift, specification, contract, one mutant
./sound all mycore                          # gate, proofs, mutants, machine code, delivery
./sound all mycore --mode embedded          # or standard, or both (the default)
./sound check mycore --arch x86_64,armv7em  # architectures, or all
./sound replay mycore                       # KLEE inputs through the real machine code (Docker)
```

Use Python 3.13 or later on x86-64 Linux (Ubuntu 24.04) or Apple silicon (macOS 26).
Both hosts use Swift 6.4.4 and SAW 1.6. See [the setup instructions](CONTRIBUTING.md) for dependencies.

| Host | Default architecture | Standard Swift targets | Embedded targets |
|---|---|---|---|
| Linux x86-64 | `x86_64` | x86-64 Linux | all eight |
| Apple silicon | `arm64` | arm64 and x86-64 macOS | all eight |

On Linux, `./sound all examples --arch x86_64,arm64` includes native standard Swift and
cross-compiled Embedded arm64. Object comparison and contract erasure check arm64 only.
`replay` is separate from `all` and needs an Apple silicon Mac with Docker.
See `./sound help` for the other commands.

## One policy, two verifiers

[Try the same release policy in both tools](docs/LEMMASWIFT.md). LemmaSwift translates the
annotated function to Dafny. Sound reads a small subset of the same comments and uses SAW to check
the optimized public entry point. The tools run independently. Each reports its own result.

```sh
./sound all examples/lemmaswift --mode embedded --arch arm64,x86_64
# Optional, with lemmaswift and Dafny installed
python3 tools/check-lemmaswift.py --sound --embedded --json comparison.json
```

Interoperability is experimental. Reuna maintains Sound independently.
The [migration guide](docs/LEMMASWIFT.md#moving-a-policy-to-lemmaswift)
explains how to check which guarantees carry over.

## Contracts in Swift

```swift
import Sound

@export(interface)
public func mean(_ x: Int32, _ y: Int32) -> Int32 {
    require(0 <= x && x <= y)
    ensuring { (m: Int32) in x <= m && m <= y }
    return x + (y - x) / 2
}
```

`sound all mean.swift` proves it, and that it never overflows. The contracts add no machine code. There are
also `old`, invariants on types, and quantifiers: see `docs/CONTRACTS.md`.

## Embedded Swift

Eight targets, from Cortex-M0 to 64-bit, with `Int` as wide as the target's; builds with a product's own
flags; models of the C and hardware functions a driver calls; and proofs about existing code without a
change to it. See `docs/EMBEDDED.md`.

## Specifications in Cryptol

For an exact result, or a published specification such as a cipher's.


```swift
public enum Clamped { case unchanged(UInt32), limited(to: UInt32) }

@export(interface)
public func clamp(_ value: UInt32, limit: UInt32) -> Clamped { … }
```
```
import Types    // generated from the Swift declarations; `sound types mycore` prints it
clamp : [32] -> [32] -> Clamped
clamp value limit = if value <= limit then Clamped_unchanged value else Clamped_limited limit
```
```toml
[[contract]]
function = "clamp"
spec = "clamp"
```

Structs become records, enums become enums, `T?` becomes `Option T`, `InlineArray<N, T>` becomes
`[N]T`. No register layout is written by hand. A failed proof is reported in Swift terms (here `examples/authz`, with `<= 1` changed to `< 1`):

```
decide(_:now:) breaks its contract in embedded/arm64/Osize: postcondition
  r.role.case = reader
  r.level = 1
  r.expires = 2147483713
  r.revoked = 0
  now = 2147483580
```

| Key in `sound.toml` | Meaning |
|---|---|
| `spec` | a Cryptol function the result must equal. With `inout`, it returns the result, then each new value. |
| `ensures` | instead of `spec`: a predicate over the inputs, then the outputs |
| `requires`, `discharged_by` | a precondition, and who guarantees it: a contract, a lemma, or `caller: …` |
| `[[lemma]]` with `prop`, `over` | a property of the specification, for every value of the Swift types in `over` |
| `[[mutant]]` with `kills`, `find`, `replace` | a wrong version of the code that the contract must refute |
| `solver` | another solver than Bitwuzla, for a contract, a lemma or the unit: `z3`, `abc`, … |
| `uncompared` | why this function's machine code cannot be compared. It is then reported as not checked. |
| `[[refute]]` with `function`, `because` | with contracts in Swift: a function that must fail, and part of the reason |
| `modes`, `swift_flags`, `cryptol_path` in `[unit]` | what the unit supports; extra compiler flags; where shared specifications are |
| `[[build]]` with `name`, `arch`, `swift_flags`, `mode` | a product's own configuration |
| `models`, `proofs`, `partial`, `unsafe`, `heap` in `[unit]` | with contracts in Swift: see `docs/EMBEDDED.md` |

## Load

Proofs are heavy, so the defaults are modest. All runs on a machine together start at most half as many tools
as it has cores, at low priority. A tool that takes too long or too much memory is stopped and reported as a failure.
When a run ends or is interrupted, everything it started ends with it.

| Variable | Meaning | Default |
|---|---|---|
| `SOUND_JOBS` | checks that one run works on at a time | half the cores |
| `SOUND_TIMEOUT` | seconds for one tool | 120 |
| `SOUND_MEMORY` | MiB for one tool and what it starts | 4096 |

## What is here

| Unit | Shows |
|---|---|
| `examples/lemmaswift` | one comment contract for a policy function and its exported entry point |
| `examples/authz` | an exact decision over an enum and a struct; a lemma; a decoder for raw bytes |
| `examples/ratelimit` | `inout`, a precondition, and a contract stated as a property |
| `examples/contracts` | a stack with contracts in Swift: an invariant, `old`, `forall` |
| `examples/sensor` | a device driver: typed errors, private state, a modelled bus, a board's build |
| `examples/buffer` | arrays, through the real allocator; a device that reports a wrong size |
| `examples/adopt` | proofs about existing code that calls C, without a change to it |
| `examples/constructs` | one function per allowed construct (`docs/SUBSET.md`) |
| `benchmarks/` | nine units ported from the test suites of SAW, ACSL by Example and Stainless, among them Salsa20, sorting, and 27 programs that must be refuted. See its README. |

`CONTRIBUTING.md` has the set-up and the rules for changes, and `SECURITY.md` how to report a wrong PASS.
`docs/TCB.md` says what a PASS means and what it trusts. `docs/PLAN.md` has the status and what is next.

Licence: Apache-2.0 (`LICENSE`). The ported benchmarks keep their own (`benchmarks/licenses/`).
