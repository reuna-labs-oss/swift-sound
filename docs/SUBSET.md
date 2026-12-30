# The subset

Enforced in three layers, each an allowlist or a compiler error. `tests/reject/` holds a program for
each exclusion. `sound selftest` checks that every one is refused in both modes, and in Embedded mode
by the layer it names.

1. **Compiler**: `-strict-memory-safety` as errors.
2. **Source**: AST node kinds in `soundlib/ast-allow.json`. Unknown kinds are refused.
3. **IR**: instructions and intrinsics reachable from the contracts. No call may leave the core;
   no indirect calls, recursion, mutable globals, floats, atomics or inline asm. (`heap = true` allows the
   few that Embedded Swift's own reference counting needs.) This layer decides: a
   closure or a generic function is fine when the compiler resolved it, and refused when it did not.

Each allowed construct has an example, in `examples/constructs` or as a program in `tests/accept/`.
Those programs are proved on a 64-bit and a 32-bit target, and each holds one false contract, which
must be refuted.

| Construct | Status |
|---|---|
| Fixed-width integers, `Int`, `UInt`, Bool | allowed. A reachable overflow trap fails the proof. |
| Structs, enums with payloads or raw values, tuples, optionals, nested; private members | allowed |
| Pattern matching, `if` and `switch` as expressions, `defer` | allowed |
| `InlineArray`, its literals, `Span`; constant tables | allowed. Indexing is proved in bounds. |
| `while`, `repeat`, `for`-`in` over ranges and `stride`, labelled `break` | allowed. Loops are unrolled, so the bound must follow from the code. |
| `inout`, `mutating`, extensions, default arguments, calls inside the core | allowed |
| `x!`, `x?.y`, `try!`, `try?` | allowed. That the trap cannot happen is proved. |
| `throws(E)`, `do`, `catch` | allowed in Embedded mode. In standard mode `throw` calls the runtime. |
| Closures, generics, protocols with their default methods | allowed inside the core, when the compiler specializes or inlines them |
| `OptionSet`, `StaticString`, noncopyable types, `@_cdecl` functions | allowed |
| A **public** generic function, or public member of a generic type or protocol | refused: a client compiles its own copy |
| Calls to C or hardware | with a model (`docs/EMBEDDED.md`) |
| Unsafe pointers | with `unsafe = true` |
| `Array` | in Embedded mode, with `heap = true` (`docs/EMBEDDED.md`) |
| Classes, `String`, closures that are kept | refused: they take memory from the heap |
| Existentials, floats, atomics, `async`, untyped `throws` | refused |
| Function values, recursion, global variables, imports | refused |

A Cryptol contract names a top-level function; methods are verified through one that calls them.
Contracts in Swift go on functions, methods, static functions and initializers. `tests/contracts/` holds a
program for each way such a contract can be false, misplaced or misleading.

At `-Osize` LLVM may merge similar functions into one that calls through a pointer, which the IR
gate refuses. Build with `-Xllvm -swiftmergefunc-threshold=0` in that case, both in `swift_flags`
and in the product.
