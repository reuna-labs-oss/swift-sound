# Embedded Swift

## Targets

`--arch` takes any of these, or `all`:

| Name | Target | `Int` |
|---|---|---|
| `arm64`, `x86_64`, `riscv64` | bare-metal 64-bit | 64 bits |
| `armv7em` | Cortex-M4, M7 | 32 bits |
| `armv6m` | Cortex-M0, M0+ | 32 bits |
| `riscv32`, `i686`, `wasm32` | | 32 bits |

`Int` has the width of the target in the proof too, so code that overflows only on a 32-bit chip fails
there and passes on arm64. AVR is not in the list: Swift 6.4.4 crashes on ordinary code for it.
Both hosts compare arm64 objects. Replay needs an Apple silicon Mac with Docker.

## The build you ship

`--arch` uses plain flags. A `[[build]]` in `sound.toml` names the flags of a real product. It runs
beside the plain targets whenever its `arch` is selected; `modes = []` in `[unit]` leaves only the builds.

```toml
[[build]]
name = "board"
arch = "armv7em"
swift_flags = ["-Xcc", "-mfloat-abi=soft", "-D", "BOARD"]   # {dir} is the directory of sound.toml
```

## Hardware and C

A driver calls functions that it does not define. The gate refuses such a call, unless `models` names
a Swift file that says what the function can do:

```swift
@_silgen_name("bus_read") public func busRead(_ register: UInt8) -> UInt32 {
    require(register & 3 == 0 && register < 0x10)   // proved at every call
    return arbitrary()                               // any value, another one at each call
}
```

- Use `@_silgen_name` when the code declares the function that way, and `@_cdecl` when it comes from a C
  header. Another type or calling convention than the code uses is an error.
- A model can write through its pointers, and can have variables:
  `nonisolated(unsafe) var writes: UInt32 = 0`. Each proof starts with them at their first values. A
  contract reads them through a function of the model, to say what the code did.
- A model is an **assumption**. If the device can do more than it says, the proof does not cover that.
  Prefer `arbitrary()`, also for what a failed call leaves behind.
- Loops that wait for a device need a bound. Volatile and memory-mapped access belongs behind such a function.
- Pointers in the code itself need `unsafe = true` in `[unit]`. Every access is proved in bounds.

`examples/sensor` is a driver with typed errors, a calibration with private state, and a modelled bus.

## Arrays

`heap = true` in `[unit]` allows `Array` in Embedded mode. The allocation, the reference counting and the
release that Embedded Swift links into the program are proved with the rest of the code, not modelled. So a proof also shows
that no array is used after it is freed, freed twice, or read or written outside its memory.

It assumes three things:

- **One thread.** Reference counts are atomic in the program and plain in the proof. An interrupt handler
  that shares an array with the code counts as a second thread. Atomics and threads in the source are refused.
- **An allocation succeeds.** What the program does without memory is not covered.
- **A leak is not an error.**

Lengths need a bound. A function that takes or returns an array cannot have a contract itself: write one
around it that builds arrays of the lengths that matter, as `examples/buffer` does.

**An allocation inside a loop is refused**, because the cost of its proof explodes. Every `append` that may
or may not allocate multiplies the heaps to keep apart. Measured on an M-series Mac, one proof each:

| Shape | Cost |
|---|---|
| a buffer shortened to a length that depends on the input | 2.5 s for up to 2 bytes, 4.1 s for up to 64 |
| `append` in a loop, as often as the input says | 1.4 s for up to 4; over 6.9 GiB for up to 6 |
| `append` of the bytes that pass a test | 1.1 s for 1 byte, 4.2 s for 2; not within 40 s for 3 |
| the same, in the form below | 0.4 s for 16 bytes |

Fill an array of a fixed size by index, and shorten it once:

```swift
var a = [UInt8](repeating: 0, count: 16), k = 0
for i in 0..<16 where x[i] > 5 { a[k] = x[i]; k += 1 }
a.removeLast(16 - k)
```

Classes of your own, `String`, dictionaries, and closures that are kept are refused as before. `replay` skips these units.

`examples/buffer` receives into a buffer from a device that may report any size, and builds a frame.

## Code that exists already

`examples/adopt` verifies part of a file without a change to it:

- `proofs` names files that are not part of the program. A function there calls the code and states a contract
  about it. It can use what is private.
- `partial = true` verifies only functions with a contract. The rest of the file may use anything, such as
  `Array`. A run lists how many functions it says nothing about.

Such proofs are of the kind `checked`: about the source, compiled with the product's flags at `-Osize`,
and not about the bytes of the product, where these functions have been inlined away.

## Outside the subset

What takes memory from the heap: `String`, classes, closures that are kept, and `Array` without `heap = true`. Also
existentials, floating point, atomics, `async`, untyped `throws`, and variables outside functions. `throw` needs
Embedded mode, since standard Swift calls the runtime for it.
