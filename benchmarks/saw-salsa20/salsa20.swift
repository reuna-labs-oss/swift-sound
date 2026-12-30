// Ported from the SAW exercises (BSD-3-Clause, Galois, Inc.; licenses/saw-script.txt):
// exercises/functional-correctness/salsa20/salsa20.c. Its C functions pass four pointers into one
// array; Swift does not allow overlapping `inout`, so `quarter` takes the array and four indices.

@inline(__always)
func rotl(_ value: UInt32, _ shift: UInt32) -> UInt32 { (value << shift) | (value >> (32 - shift)) }

@inline(__always)
func quarter(_ x: inout InlineArray<16, UInt32>, _ a: Int, _ b: Int, _ c: Int, _ d: Int) {
    x[b] = x[b] ^ rotl(x[a] &+ x[d], 7)
    x[c] = x[c] ^ rotl(x[b] &+ x[a], 9)
    x[d] = x[d] ^ rotl(x[c] &+ x[b], 13)
    x[a] = x[a] ^ rotl(x[d] &+ x[c], 18)
}

@export(interface)
public func quarterround(_ y: inout InlineArray<4, UInt32>) {
    y[1] = y[1] ^ rotl(y[0] &+ y[3], 7)
    y[2] = y[2] ^ rotl(y[1] &+ y[0], 9)
    y[3] = y[3] ^ rotl(y[2] &+ y[1], 13)
    y[0] = y[0] ^ rotl(y[3] &+ y[2], 18)
}

@export(interface)
public func rowround(_ x: inout InlineArray<16, UInt32>) {
    quarter(&x, 0, 1, 2, 3)
    quarter(&x, 5, 6, 7, 4)
    quarter(&x, 10, 11, 8, 9)
    quarter(&x, 15, 12, 13, 14)
}

@export(interface)
public func columnround(_ x: inout InlineArray<16, UInt32>) {
    quarter(&x, 0, 4, 8, 12)
    quarter(&x, 5, 9, 13, 1)
    quarter(&x, 10, 14, 2, 6)
    quarter(&x, 15, 3, 7, 11)
}

@export(interface)
public func doubleround(_ x: inout InlineArray<16, UInt32>) {
    columnround(&x)
    rowround(&x)
}

@inline(__always)
func littleendian(_ b: InlineArray<64, UInt8>, _ i: Int) -> UInt32 {
    UInt32(b[i]) | UInt32(b[i + 1]) << 8 | UInt32(b[i + 2]) << 16 | UInt32(b[i + 3]) << 24
}

/// The core function, on a 64-byte block.
@export(interface)
public func hash(_ seq: inout InlineArray<64, UInt8>) {
    var x = InlineArray<16, UInt32>(repeating: 0)
    var i = 0
    while i < 16 {
        x[i] = littleendian(seq, 4 * i)
        i += 1
    }
    var z = x
    i = 0
    while i < 10 {
        doubleround(&z)
        i += 1
    }
    i = 0
    while i < 16 {
        let w = z[i] &+ x[i]
        seq[4 * i] = UInt8(truncatingIfNeeded: w)
        seq[4 * i + 1] = UInt8(truncatingIfNeeded: w >> 8)
        seq[4 * i + 2] = UInt8(truncatingIfNeeded: w >> 16)
        seq[4 * i + 3] = UInt8(truncatingIfNeeded: w >> 24)
        i += 1
    }
}
