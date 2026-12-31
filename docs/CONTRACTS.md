# Contracts in Swift

For comment contracts shared with Midspiral, see [LemmaSwift interoperability](LEMMASWIFT.md).

Native Swift contracts use design by contract, in the style of Stainless. The contract is
Swift, in the function it describes, and no Cryptol is needed.

```swift
import Sound

public struct Stack: Invariant {
    public internal(set) var size: UInt32
    var data: InlineArray<8, Int32>
    public var invariant: Bool { size <= 8 }

    @export(interface)
    public mutating func push(_ v: Int32) {
        require(size < 8)
        ensuring { size == old(size) + 1 && data[Int(old(size))] == v }
        ensuring { forall(0..<8) { i in i < Int(old(size)) ==> data[i] == old(data[i]) } }
        data[Int(size)] = v
        size += 1
    }
}
```

`sound all Stack.swift` checks it. A `sound.toml` without `spec` does the same for several files, and adds
mutants. `library/Sound.swift` is the module to import; compile it as a module of that name.

| Contract | Meaning |
|---|---|
| `require(c)` | what the caller must make true. First in the body. |
| `ensuring { (r: T) in c }`, `ensuring { c }` | what holds afterwards, of the result, `self` and `inout` parameters. First in the body; give the closure parameter its type. |
| `throwing { (e: E) in c }` | what holds of the error, `self` and `inout` parameters when the function throws. A throwing function with an `ensuring` needs one. |
| `old(e)` | in `ensuring` and `throwing`: the value of `e` at the start |
| `holds()` | the function returns true for every input: a lemma |
| `check(c)` | `c` is true whenever control gets here |
| `Invariant` | a protocol: `invariant` holds of every value of the type that a verified function receives or returns |
| `forall(0..<n) { i in c }`, `exists`, `a ==> b` | ordinary functions, for use in conditions |

Every function that is not private is verified, also without a contract: it must never trap, for any
input its `require` allows. That covers overflow, division by zero and indices. A private function is
verified by itself when it has a contract, and inside its callers otherwise. So are an internal one that
takes a closure or a noncopyable value, and a generic one, which can have only `require` and `check`.

## Two proofs

- **`prove`**: each public function, in the IR that ships, in every mode, architecture and level selected.
- **`checked`**: the same source with each `require` and `check` turned into an obligation, at one level. It
  shows that a caller meets the preconditions of what it calls, also inside conditions, and it covers
  internal functions. This code never ships.

`erased` then shows that the contracts leave nothing behind: swiftc emits the same machine code with and
without them. A failure names the contract and an input:

```
forgets(_:) in embedded/arm64/Osize (checked): Stack.swift:34: precondition of Stack.top(): size > 0
  s.size = 0
```

`[[refute]]` in `sound.toml`, with `function` and `because`, lists functions that must fail, and why.

## Limits

- **Nothing is checked at run time.** A caller in another module that breaks a `require` gets no warning.
  Verify the caller as well, or validate its input before the call.
- An invariant is not checked between functions: a function may break it, call another one, and mend it.
- Everything is unrolled and inlined. Loops need a bound that follows from the code, recursion is refused,
  and there is no `decreases` or loop invariant. A callee is analysed again at each call; its contract
  is not used in place of its body.
- Integers are Swift's, and overflow is a trap. There is no unbounded integer.
- Not supported: contracts on properties and subscripts (public computed ones are refused).
- A condition cannot change anything: it is compiled with everything passed by value.
