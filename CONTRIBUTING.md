# Contributing

## Where contributions help most

Reuna [plans to retire Sound](docs/PLAN.md#planned-obsolescence) once we can move our
workloads to [Midspiral’s LemmaSwift](https://github.com/midspiral/LemmaSwift).
We especially welcome fixes for incorrect verification results, small examples that expose
differences between the tools, and changes that make the LLVM checks easier to reuse.
For a shared example, include a passing case and a one-line change that should fail.
Report a false PASS [privately](SECURITY.md).

## Set up

Use Python 3.13 or later. On macOS 26 use an Apple silicon Mac with the Xcode command line tools.
On x86-64 Linux use Ubuntu 24.04 with a C/C++ build environment, curl, tar, gzip, coreutils
and procps. Install Python 3.13 separately if the system Python is older. The Linux downloads
are about 1.3 GB together and install under `~/.cache/swift-sound/`. Both scripts check
new downloads against SHA-256 digests in `toolchain.lock`.

```sh
tools/fetch-swift.sh            # Swift from swift.org
tools/fetch-saw.sh              # SAW and its solvers
./sound selftest                # sound's own tests
uvx pre-commit install          # the linters, before each commit
```

`uvx pre-commit run --all-files` runs every linter now: ruff, pyright, shellcheck, actionlint, zizmor, typos, REUSE and
gitleaks. CI runs the same.

## Changing sound

- **A wrong PASS is the worst bug.** When in doubt, refuse. An error in `sound` itself is a FAIL, never a pass.
- **Every rule needs a test that it refuses what it should**, not only one that it accepts what it should. `tests/reject` is
  for source and IR, `tests/contracts` for contracts, `tests/units` for models and arrays, and the `encoding` group in
  `soundlib/tasks.py` for rewrites of the IR.
- **A new rewrite or assumption goes into `docs/TCB.md`** in the same change.
- **A new feature has to scale.** Measure how the cost of a proof grows with its bounds, and put the numbers in the pull request.
  What grows exponentially is refused with a reason (`docs/PLAN.md`, decision 16).
- **A new version of Swift, SAW or KLEE** is a change of its own, with a full run.

Before a pull request:

```sh
./sound selftest
python3 -m tools.check_rewrites --json results/rewrites.json
./sound all examples --arch arm64,armv7em         # macOS
./sound all examples --arch x86_64,arm64,armv7em  # Linux
./sound all benchmarks          # when soundlib changed
./sound replay examples         # when ir.py, harness.py or objects.py changed; macOS with Docker
```

The Linux and macOS pull request jobs publish JSON reports. Both jobs also run
`python3 tools/check-examples.py results/examples.json` after `./sound all examples` with
`--json results/examples.json` and the architectures above. This requires selected proofs,
delivery checks, a mutation and arm64 machine-code checks to pass even when other checks skip.
Review the full report for exclusions outside this set.

## Testing LLVM rewrites

Run `python3 -m tools.check_rewrites` from the repository root. This compiles and runs
only the bundled fixtures and generated arithmetic cases with the pinned toolchain's
Clang on the host. Both pull request jobs include `rewrites.json` in their artifacts.

Keep `tools/llvm_oracle.py` independent of `soundlib`. Use the [LLVM language reference](https://releases.llvm.org/21.1.0/docs/LangRef.html)
to express the expected result. Add a case that exercises the rewrite, a check that it fired,
and a deliberate error that the comparison can detect. A compiler failure, crash or missing
test case fails the run. See [the trust boundary](docs/TCB.md) for the limits of this test.

## Checking scalar rewrites with Alive2

The separate Linux CI job builds [Alive2 v21.0](https://github.com/AliveToolkit/alive2/tree/v21.0)
from the commit pinned in `tools/build-alive2.sh`. It needs LLVM 21 with RTTI, Z3 development
headers, Git, CMake, Ninja, re2c, a C++20 compiler and Python 3.13. See the `alive2` job in
`.github/workflows/verify.yml` for the Debian 13 packages and backports source.

```sh
tools/build-alive2.sh
python3 -m unittest discover -s tests
python3 -m tools.check_alive2
```

Use `--alive-tv /path/to/alive-tv` for an existing build. The job saves every generated
LLVM pair, the verifier output and `summary.json` under `results/alive2/`. To reproduce
a single check, run the following from the repository root.

```sh
.sound/alive2/alive-tv --always-verify --bidirectional --smt-to=30000 results/alive2/shl_nsw_i64.ll
```

Check the verdict in both directions. The process can exit zero on a failed proof.
The five `control_*` inputs intentionally produce counterexamples. Keep the reference
independent of the rewrite implementation when extending the operation matrix.

## Porting a benchmark

Name the source and its commit in `benchmarks/README.md`, put its licence text in `benchmarks/licenses/`, and add the
path to `REUSE.toml`. Code under a licence that cannot be combined with Apache-2.0 does not go in.

Contributions are under Apache-2.0, as in section 5 of the licence.
