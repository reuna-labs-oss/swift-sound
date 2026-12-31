# One policy, two verifiers

A reservation can be committed only while its policy revision is current, the clock is
strictly before expiry and authorization has not been revoked. If those checks succeed,
the function must also accept. That second direction catches a function that denies everything.

[Policy.swift](../examples/lemmaswift/Core/Policy.swift) contains one implementation and one
contract. The authorization inputs are already validated. This small predicate does not establish
that the clock is trustworthy or that a storage transaction is atomic.

```swift
//@ verify
//@ requires expiry > 0
//@ ensures \result ==> current == reserved && now < expiry && !revoked
//@ ensures current == reserved && now < expiry && !revoked ==> \result
func mayCommit(_ current: UInt64, _ reserved: UInt64, _ now: UInt64, _ expiry: UInt64, _ revoked: Bool) -> Bool {
    return current == reserved && now < expiry && !revoked
}
```

## Run the checks

After [setting up Sound](../CONTRIBUTING.md), run these commands from the repository root.

```sh
./sound all examples/lemmaswift --mode embedded --arch arm64,x86_64 -v
# Separately, with lemmaswift and Dafny on PATH
python3 tools/check-lemmaswift.py
```

The second command runs LemmaSwift and Dafny independently on temporary copies of
the example and the [bounds and permissions fixture](../tests/interop/bounds/Core/Policy.swift).
Both originals must verify. The runner then applies each change to a fresh copy of the original
source and requires a postcondition failure in the named function. A timeout, compiler error or
missing proof fails the run.

| Deliberate change | LemmaSwift | Sound |
|---|---|---|
| Permit equality at expiry | Reject in `mayCommit` | Reject at `commitGate` |
| Return the upper bound for an input below the lower bound | Reject in `clamp` | Reject at `bounded` |
| Let a delegate bypass revocation | Reject in `allowed` | Reject at `canUse` |
| Forward the current revision twice | Outside the selected function | Reject at `commitGate` |

To check that the two readers agree on a unit, put `lemmaswift` on PATH and run

```sh
./sound check examples/lemmaswift --lemmaswift-extract --mode embedded --arch arm64 --opt Osize --json sound.json
```

This invokes `lemmaswift extract` once per source file. Sound independently checks schema 1,
the selected declarations in order, their locations, syntax, parameter names, labels and types,
return types, and ordered directives. Unsupported annotations, unexpected fields or a missing
tool fail the check. The `lemmaswift_extraction` object records source hashes, selected names,
extractor version and schema. This option runs no Dafny proof. The extractor supplies clause
strings, so agreement alone cannot establish that both tools interpret every expression identically.

For both proof runs and a combined report, use

```sh
python3 tools/check-lemmaswift.py --sound --embedded --json comparison.json
```

The host run uses standard Swift. `--embedded` adds experimental x86-64 and AArch64
bare-metal compiler contexts outside LemmaSwift's documented Apple platform assumptions.
The 32-bit targets in Sound remain outside this comparison. With `--sound`, each case requires
matching source hashes, selected functions, Sound's checked and optimized (`-Osize`) proofs,
delivery and mutant checks. The report preserves individual Sound skips, including object
comparison on x86-64. Without that flag the `sound` field is null. Require a zero process
exit status and `ok: true` before consuming the report. Keep the report with the exact
revisions of both tools used to produce it.

The compatibility reference is [Midspiral's LemmaSwift 0.1.0](https://github.com/midspiral/LemmaSwift/tree/04acd62755410a4d021b78b9962c1d4a9b002754)
with Dafny 4.11.0. Follow its installation instructions for the upstream macOS build.
Sound runs without either dependency. Sound's normal example CI checks the Sound side only.

| Evidence | Scope |
|---|---|
| LemmaSwift `check` | Dafny verifies the translated `mayCommit` source and its modeled safety obligations. |
| Sound `checked` | The instrumented Swift build checks the internal function and obligations at calls that reach a precondition. |
| Sound `prove` | SAW checks the public `commitGate` entry against the same clauses on optimized IR for each selected build. |
| Sound `mutant` | Allowing equality at expiry or passing the wrong revision must produce a counterexample. |
| Sound `deliver` and `corres` | Check the importing client and, on arm64, object correspondence. Read skipped checks separately. |

## Moving a policy to LemmaSwift

Sound supports [a subset](#supported-comments) of the `//@` syntax from
[Midspiral’s LemmaSwift](https://github.com/midspiral/LemmaSwift). You can keep these
contracts with your Swift code as you migrate.

Start with the wrong-revision test above. If `commitGate` passes the current revision twice,
`mayCommit` can still satisfy every clause. A proof of `mayCommit` alone will miss the bug.
Before dropping the Sound check, make sure your replacement checks the exported entry point
and catches that mistake. Repeat the comparison for the builds you ship, including any
object and delivery checks you depend on. Treat a skipped check as a gap in coverage.

See [Reuna’s retirement plan](PLAN.md#planned-obsolescence) for the project milestones.

## Why the wrapper exists

Sound requires `@export(interface)` on public Swift proof entries to prevent a client from
silently using a reoptimized copy. The reference LemmaSwift frontend rejects this attribute on
a selected declaration. Keep it on a thin public wrapper and select the internal function
with `//@ verify`. In [sound.toml](../examples/lemmaswift/sound.toml) bind the same contract
to the wrapper.

```toml
[unit]
sources = ["Core/Policy.swift"]
lemmaswift = { mayCommit = "commitGate" }
```

The mapping requires matching parameter names, order, types and return type. Sound proves each
function against the contract independently. A partial specification can allow different answers.
The caller of either function must satisfy every `requires` clause. There is no runtime guard.
The wrapper can be removed once your build no longer needs the public entry point or an
upstream tool can check it directly. Keep proof results for the configurations you actually ship.

## Supported comments

Use a separate Swift contract unit without a Cryptol `spec`, native contracts, models or proof
files. Sound recognizes `//@` automatically in these units. Cryptol units continue to use their
explicit specification, independently of comments. Sound reads its own build configuration.
It does not import `lemmaswift.toml`, Dafny edits, compiler settings or proof results.

- Put one `//@ verify`, optional `//@ requires` clauses and at least one `//@ ensures` on
  consecutive lines immediately above a function. Each directive occupies one line.
- Use uniquely named, non-generic free functions with named, by-value parameters and a
  nonthrowing scalar result. Use `Bool`, `UInt8`, `UInt16`, `UInt32`, `UInt64`, `Int32` or `Int64`.
  Reserve the `sound_` prefix for the harness. Each public function must have a contract
  or an explicit mapping. An internal function alone only receives the checked source proof.
- Use parameter names, `\result` in postconditions, Boolean literals, nonnegative decimal
  integers that fit the comparison type, parentheses, `!`, comparisons, `&&`, `||`, `==>` and
  `<==>`. Implication and equivalence associate right. Comparisons do not chain.
  Expressions have a 128-token limit. Swift typechecks the resulting predicates.
- Use plain unconditional code and line comments. The restricted reader rejects block comments,
  double quotes, pound signs, imports and type declarations. Keep unrelated code in another unit.

Unsupported directives fail the check. In particular, Sound never converts assumptions or external
contracts into facts. Mathematical arithmetic in LemmaSwift specifications cannot in general be
replaced by Swift machine arithmetic. Use native Sound or Cryptol specifications in separate
units for richer checks. See the [trust boundary](TCB.md) before interpreting a PASS.

## Contributing

A useful compatibility report includes a small shared Swift file, both build configurations,
both tool revisions and the expected outcome. Pair a passing case with a one-line change that
should fail. Report a false PASS [privately](../SECURITY.md). Keep target-dependent checks
visible when changing verifiers. No change to either project's license is needed to run them
separately.
