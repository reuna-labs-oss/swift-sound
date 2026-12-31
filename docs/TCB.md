# What a PASS means, and what it trusts

**It means:** in each configuration listed in the results, for every value of the parameter types
that satisfies the precondition, the function terminates without trapping or undefined behaviour
and its result satisfies the contract.

A run covers the configurations listed as checked. A skipped check provides no evidence.
Cryptol lemmas run once per mode, architecture and named build. The optimization levels share
the same Swift type environment.

**It trusts:**

| Trusted | What checks it |
|---|---|
| The specification says what you meant | mutants; lemmas about the specification |
| SAW 1.6, Crucible, Cryptol, Bitwuzla (proofs), Yices (which paths are possible) and Z3 (that a precondition can be met) | `sound replay`: up to 400 KLEE-derived inputs per function run in the real arm64 objects, judged by the contract. Testing, not proof. |
| LLVM's code generation | the same replay |
| The generated harness and `Types.cry` give a field the same meaning in Swift and in Cryptol | mutants, and the nested types in `examples/constructs` |
| `soundlib`: slicing, merging, and the rewrites below | `corres`, `selftest`, mutants and the differential tests below. It has had no independent review. |
| The caller meets the precondition | `discharged_by` names a contract or lemma, or says `caller:`. The tool checks that the name exists, not the argument. |
| A model in `models` allows everything the real C or hardware function can do | not checked. Only its type and calling convention are. |
| The other functions of a unit with `partial` do not break an invariant that a contract relies on | not checked; the run says how many there are |
| `memcpy`, when compiled code calls it | not checked: it is the platform's |
| With `heap = true`: one thread runs the code, `posix_memalign` succeeds and returns memory that is not in use, `free` frees it | atomics and threads in the source are refused; the rest is not checked |
| Other code does not corrupt the core's memory, or build an enum from raw bytes | not checked |

**Contracts in Swift.** Their conditions are compiled by swiftc and run in the harness. What is ours is
finding them in the AST, copying their text, and pointing `old(..)` at the first values. A contract
function that is mentioned anywhere it is not understood is an error, never ignored. That callers in
the same module meet a precondition is proved; callers in other modules are trusted. `replay`
covers public functions, and judges them with the same conditions.

**LemmaSwift comments.** In Swift contract units, `soundlib/lemmaswift.py` binds directive blocks
to compiler declaration ranges and lowers a [restricted grammar](LEMMASWIFT.md) to Swift Boolean
expressions. This translation and the explicit mapping to public entry points are trusted.
The checked build inserts precondition obligations at function entry. The shipping build uses
the unchanged source. A shared predicate can still encode the wrong requirement. Agreement on an
example does not prove equivalence of the translators, build configurations or verifiers.

**Private members.** The harness is compiled beside a copy of the source in which `private` says
`internal`, so that it can build any value. In `prove` the core itself is compiled unchanged. In `checked`
the copy is what is proved. A name that means something else once it is visible would differ there.

**Unused register bits.** Swift packs small values into registers and can leave bits that mean
nothing. The proof covers those bits as the harness's compiler sets them. If a miscompiled core
read them, another caller could see another answer.

**The proved IR is the shipped code: arm64 only.** `corres` generates code from the proved slice
and compares it with swiftc's own object, instruction by instruction, with jump tables and class data. For each
unit's mutants it is also checked to notice the change. It does not cover a later link step or LTO.
For x86_64 and riscv64 it reports "not checked".

A function can also fail this comparison although nothing is wrong: LLVM's text form of the IR drops
the order of some internal lists, and that order steers code generation. The comparison then fails,
until the contract says `uncompared` with a reason; from then on it reports "not checked". The
Salsa20 block in `benchmarks/` is the only case so far. Its proof holds for the IR, and `replay`
tests its machine code.

**Differential tests of the rewrites.** `python3 -m tools.check_rewrites` compiles the original
LLVM and two rewritten copies with the host Clang from the Swift toolchain at `-O0`.
A separate Python model uses unbounded integer arithmetic. For defined results all three
executions must agree with the model. For inputs where the model predicts poison, only
the rewritten copies run. One supplies zero for the arbitrary value and the other supplies
all ones. Each must return its supplied value. These are two samples of the arbitrary value.

The suite checks flagged addition, subtraction and multiplication, shifts and saturating
addition and subtraction. It enumerates all operand pairs for 1, 4 and 8 bits and uses boundary
values and seeded inputs for 16, 32 and 64 bits. It also exercises offset folding, broadcasts,
valid boolean loads and an unused poison argument. Three deliberately incorrect rewrites must
produce numerical mismatches. This tests the selected rewrites on the host. It neither proves
their equivalence in general nor checks the solver, all LLVM semantics or other target layouts.

**Alive2 translation validation.** For each of the 21 operation variants above, CI checks
an isolated LLVM function at widths 1, 4, 8, 16, 32 and 64. Each comparison must refine
in both directions. Ordinary forward refinement alone permits replacing poison with a
concrete value. That could hide a case the proof must consider.

- For flagged arithmetic and shifts the reference computes overflow at double width,
  checks discarded bits and guards out-of-range shifts. It selects a symbolic input
  whenever the original operation would be poison. The generated rewrite receives that
  same input in place of the one call that supplies arbitrary bits. All operands and
  that input are defined bit patterns (`noundef`). This checks all possible choices for
  a single operation, including ones the two native samples miss.
- For saturation the reference calls the LLVM intrinsic. The test checks the generated
  wrapper's argument order and compares the helper body directly, since Alive2 checks
  individual functions.
- The isolated tests inspect the replacement bits directly, so their fixture adapter
  removes the return check. A separate 21 comparisons leave the checks intact. They
  compare against the original LLVM with `noundef` returns for masks, branch merges,
  selects, chained operations, two independent sources and exact shifts at 8, 32 and
  64 bits. Each replacement has its own symbolic input.
- Three deliberate errors must yield value counterexamples. Dropping `nuw` or disabling
  the return check must pass forward refinement but fail in reverse. Incomplete proofs
  fail CI.

The reference, test adapters, Alive2, LLVM and Z3 are trusted for this evidence. The
contexts are examples. They do not prove the eligibility analysis for arbitrary code,
the SAW encoding or equivalence for whole Swift functions.

**Rewrites in SAW's copy of the IR:**

- *Speculated arithmetic and shifts.* The first run is strict. If SAW reports poison creation,
  Sound may retry with arbitrary bits for overflow or an invalid shift. It follows every use
  within that function. A branch, selector condition, address, call, ordinary store or
  unsupported use keeps the producer strict. Quoted local names disable this retry for
  the function. Only plain scalar operands are rewritten.
- *Defined outputs.* A separate boolean records whether a rewritten result stands for
  poison. Ordinary data operations propagate it even through `and 0`. A scalar `select`
  takes the flag of its chosen operand and a scalar `phi` the flag on the incoming
  edge. A `freeze` stops propagation. Aggregates conservatively combine the flags of
  all fields, which may reject valid programs. Every tracked return and write through
  a single-use `noalias` output must prove the flag clear. The inserted `udiv` in
  `.arb.ll` creates a division-by-zero obligation in SAW if the flag is set. This
  requirement applies even when the contract ignores the output and even for a return
  without `noundef`. It applies to the rewritten operations, not every source of poison
  in LLVM.
- *Literal poison or undef for an unused parameter* becomes zero only for a matching integer or pointer
  that the callee never mentions. The allowed parameter attributes on both sides are `readnone`,
  `captures(none)` and `swiftself`. Any others block the rewrite. In particular, LLVM's `noundef`
  requires a defined argument at the call even when the callee does not use the value.
- *The data layout* of 32-bit Arm and RISC-V, which SAW cannot parse, is replaced by that of wasm32. Integers
  and pointers have the same size and alignment in both. A layout with anything else in it is refused, and so
  is a struct that holds a vector, which is aligned differently.
- *`load i1`* becomes a byte load, with a proof that the byte is 0 or 1.
- *Broadcasts* fill the lanes nobody reads with zero, only when every use reads lane 0.
- *Addresses outside an object*, such as one element before an array, are folded into the step that
  brings them back inside. LLVM defines them when they are not `inbounds`; SAW refuses them.
- *Saturating add and subtract* are spelled out.
- *Functions without a name*, which LLVM makes when it merges equal ones, get one. SAW takes all of them for
  the same function, and would prove the wrong one. A file that still has one is refused.
- *Poison on a path that does not use the value* becomes zero, with a flag beside it. Every use of the value
  must prove that the flag is not set.

With `heap = true` also:

- *Atomic operations* are plain ones. That is the assumption of one thread.
- *The order of pointers.* Swift compares addresses to see whether a move overlaps. For two allocations LLVM
  leaves the order open, and SAW's lax ordering always gives the same answer. So only a question whose answer does not
  depend on the order may be asked: whether an address is inside a range. Each comparison proves that it is one.
- *The release of an object* goes through its class to a function. In the copy the class holds a number for
  it, and each number calls its function by name. Any other is refused.
- *The shared empty array and the class of constant arrays* are constants, so that a write to them is refused.

SAW ignores some newer LLVM facts, such as `range` on results. If the compiler stated one wrongly,
this would not notice.
