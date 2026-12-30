// Ported from the SAW test suite (BSD-3-Clause, Galois, Inc.; licenses/saw-script.txt):
// intTests/test_intro_examples and exercises/functional-correctness.

// ---------------------------------------------------------------- ffs.c: find first set
@export(interface)
public func ffsRef(_ word: UInt32) -> UInt32 {
    if word == 0 { return 0 }
    var i: UInt32 = 0
    while i < 32 {
        if (1 << i) & word != 0 { return i + 1 }
        i += 1
    }
    return 0
}

@export(interface)
public func ffsImp(_ word: UInt32) -> UInt32 {
    var i = word
    var n: UInt32 = 1
    if i & 0xffff == 0 { n += 16; i >>= 16 }
    if i & 0x00ff == 0 { n += 8; i >>= 8 }
    if i & 0x000f == 0 { n += 4; i >>= 4 }
    if i & 0x0003 == 0 { n += 2; i >>= 2 }
    return i != 0 ? n + ((i &+ 1) & 1) : 0
}

/// The musl version: a De Bruijn sequence and a table.
@export(interface)
public func ffsMusl(_ x: UInt32) -> UInt32 {
    let debruijn32: InlineArray<32, UInt8> = [
        0, 1, 23, 2, 29, 24, 19, 3, 30, 27, 25, 11, 20, 8, 4, 13,
        31, 22, 28, 18, 26, 10, 7, 12, 21, 17, 9, 6, 16, 5, 15, 14,
    ]
    if x == 0 { return 0 }
    return UInt32(debruijn32[Int(((x & (0 &- x)) &* 0x076b_e629) >> 27)]) + 1
}

// ---------------------------------------------------------------- popcount.c, from Hacker's Delight
@export(interface)
public func popCount(_ v: UInt32) -> UInt32 {
    var x = v
    x = x &- ((x >> 1) & 0x5555_5555)
    x = (x & 0x3333_3333) &+ ((x >> 2) & 0x3333_3333)
    x = (x &+ (x >> 4)) & 0x0f0f_0f0f
    x = x &+ (x >> 8)
    x = x &+ (x >> 16)
    return x & 0x0000_003f
}

@export(interface)
public func popCountMul(_ v: UInt32) -> UInt32 {
    var x = v
    x = x &- ((x >> 1) & 0x5555_5555)
    x = (x & 0x3333_3333) &+ ((x >> 2) & 0x3333_3333)
    x = (x &+ (x >> 4)) & 0x0f0f_0f0f
    return (x &* 0x0101_0101) >> 24
}

/// A loop whose bound is nowhere in the code: it ends because each round clears a bit.
@export(interface)
public func popCountSparse(_ v: UInt32) -> UInt32 {
    var x = v
    var n: UInt32 = 0
    while x != 0 {
        n += 1
        x &= x - 1
    }
    return n
}

// ---------------------------------------------------------------- xor-swap.c, max-ptr-xor.c
@export(interface)
public func swapXor(_ x: inout UInt32, _ y: inout UInt32) {
    x = x ^ y
    y = x ^ y
    x = x ^ y
}

/// Leaves the larger value in `q`.
@export(interface)
public func maxPtr(_ p: inout Int32, _ q: inout Int32) {
    if p > q {
        p = p ^ q
        q = p ^ q
        p = p ^ q
    }
}

// ---------------------------------------------------------------- mask.c, add-comm.c
@export(interface)
public func mask(_ x: UInt8) -> UInt8 { x | 0x03 }

@export(interface)
public func add2(_ x: UInt32, _ y: UInt32) -> UInt32 { (y &+ 1 &+ x) &- 1 }

// ---------------------------------------------------------------- point.c
public struct Point {
    public var x: UInt32
    public var y: UInt32
}

@inline(__always)
func pointEq(_ a: Point, _ b: Point) -> Bool { a.x == b.x && a.y == b.y }

@export(interface)
public func pointAdd(_ a: Point, _ b: Point) -> Point {
    // Save an addition by checking for zero.
    let zero = Point(x: 0, y: 0)
    if pointEq(a, zero) { return b }
    if pointEq(b, zero) { return a }
    return Point(x: a.x &+ b.x, y: a.y &+ b.y)
}

// ---------------------------------------------------------------- u128.c: high word first
@export(interface)
public func incrementU128(_ x: inout InlineArray<2, UInt64>) {
    x[1] = x[1] &+ 1
    if x[1] == 0 { x[0] = x[0] &+ 1 }
}
