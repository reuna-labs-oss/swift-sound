// Ported from Stainless, frontends/benchmarks/{verification,imperative}/invalid: programs with a false
// contract or a possible failure. sound.toml lists those that must be refuted, and why. The rest are
// the parts that upstream calls correct.
import Sound

// ---- ADTInvariantCheck, CopyInv, InvalidInvariantCopy

struct Foo: Invariant {
    let x: Int32
    var invariant: Bool { x != 0 }
}
func fooFailed1(_ x: Int32) -> Foo { Foo(x: x) }
func fooFailed2() -> Foo { Foo(x: 0) }
func fooFailed3(_ x: Int32) -> Foo { require(x <= 0); return x < 10 ? Foo(x: x) : Foo(x: x - 10) }
func fooOk1() -> Foo { Foo(x: 1) }
func fooOk2(_ x: Int32) -> Foo { require(x > 0); return Foo(x: x) }

struct Bar: Invariant {
    let arg1: Int32, arg2: Int32?
    var invariant: Bool { arg1 > 0 || arg2 != nil }
}
func barFailed1() -> Bar { Bar(arg1: -1, arg2: nil) }
func barOk1() -> Bar { Bar(arg1: -1, arg2: 1) }
func barOk2() -> Bar { Bar(arg1: 12, arg2: nil) }

struct NonNegative: Invariant {
    let x: Int32
    var invariant: Bool { x >= 0 }
}
func copyClass(_ mc: NonNegative, _ x: Int32) -> NonNegative { NonNegative(x: x &+ x) }

// ---- Array1, Array3, i1948c, and Array1 of the imperative ones

func arrayTooShort(_ a: InlineArray<2, Int32>) -> Int32 { a[2] }

func arrayFind(_ c: InlineArray<8, Int32>, _ i: Int32) -> Int32 {
    require(i >= 0)
    ensuring { (r: Int32) in r > 0 }
    return c[Int(i)] == i ? 42 : 12
}

func arraySet(_ arr: inout InlineArray<8, Int32>, _ i: Int, _ j: Int) {
    require(0 <= i && i < 8)
    require(0 <= j && j < 8)
    ensuring { arr[j] == old(arr)[j] }
    arr[i] = 0
}

func arrayStored() -> Int32 {
    ensuring { (r: Int32) in r == 0 }
    var a: InlineArray<5, Int32> = [0, 0, 0, 0, 0]
    a[2] = 3
    return a[2]
}

// ---- Asserts1, AssertFalsePosition, and Assert1 of the imperative ones

func assertsFoo(_ a: Int32) -> Int32 {
    require(a > 0)
    ensuring { (res: Int32) in res > a && res < 2 }
    let b = a
    check(b > 0)
    return b &+ assertsBar(1)
}

func assertsBar(_ a: Int32) -> Int32 {
    require(a > 0)
    ensuring { (res: Int32) in res > a && res > 2 }
    let b = a
    check(b > 0)
    return b + 2
}

func assertFalse(_ x: Int32) -> Int32 { check(false); return x }

func assertAfterChange() -> Int32 {
    var a: Int32 = 0
    a += 1
    check(a == 0)
    return a
}

// ---- BVDivision2, BVRemainderByZero

func division(_ x: Int32, _ y: Int32) -> Int32 { x / y }
func remainder(_ x: Int32, _ y: Int32) -> Bool { require(x != Int32.min); return x % y == 10 }

// ---- BinarySearch1: no precondition. BinarySearch3: (lo + hi) / 2 cannot overflow with 8 elements, so
// ---- it is Mean that shows that famous bug.

func search1(_ arr: InlineArray<8, Int32>, _ x: Int32, _ from: Int32, _ to: Int32) -> Bool {
    require(from > -1000 && to < 1000)
    var lo = from, hi = to
    while lo <= hi {
        let i = (lo + hi) / 2
        let y = arr[Int(i)]
        if x == y { return true }
        if x < y { hi = i - 1 } else { lo = i + 1 }
    }
    return false
}

func meanOverflow(_ x: Int32, _ y: Int32) -> Int32 {
    require(x <= y && x >= 0 && y >= 0)
    ensuring { (m: Int32) in m >= x && m <= y }
    return (x + y) / 2
}

// ---- Bytes

func byteTest(_ b: Int8) -> Int32 { require(b % 2 != 0); return b > 0 ? 0 : 1 }
func byteFun(_ b: Int8) -> Int32 { byteTest(b) }
func byteGun(_ b: Int8, _ c: Int8) -> Int32 {
    ensuring { (res: Int32) in -128 <= res && res <= 127 }
    return Int32(b) + Int32(c)
}

// ---- PreInSpecs: a precondition broken inside a contract

func g(_ i: Int32) -> Bool { require(i >= 0); holds(); return i >= -1 }
func invoke(_ i: Int32) -> Int32 {
    require(i >= 0 && i < 100)
    ensuring { (_: Int32) in g(i - 1) }
    return i + 1
}
func invoke2(_ i: Int32) -> Int32 { require(g(i)); return 0 }

// ---- StaticChecks2, StaticChecks3, EnsuringBoolean, TupleBlockVCs

func sumGrows(_ n: Int32, _ m: Int32) { check(Int64(n) + Int64(m) > Int64(n)) }
func sumNotNegative(_ n: Int32, _ m: Int32) -> Int64 {
    require(n >= 0)
    ensuring { (r: Int64) in r >= 0 }
    return Int64(n) + Int64(m)
}
func ensuringFalse(_ mod: Int32) { require(mod >= 1); ensuring { false } }
func pair(_ i: Int32) -> (Int64, Int64) { let j = Int64(i) + 1; check(j >= 0); return (j, j) }

// ---- ShiftBeyondWidth: false for Scala's shift, which is Swift's &<<, and true for Swift's <<.

func shiftMasked(_ x: Int32) { require(x == 33); check(Int32(1) &<< x == 0) }
func shiftSmart(_ x: Int32) { require(x == 33); check(Int32(1) << x == 0) }

// ---- PackedFloat8: this addition is not associative

struct PackedFloat8 {
    let underlying: UInt8
    func mant() -> Int32 { Int32(underlying >> 4) }
    func exp() -> Int32 { Int32(underlying & 0xF) }
    static func of(_ mant: Int32, _ exp: Int32) -> PackedFloat8 {
        require(0 <= mant && mant <= 15 && 0 <= exp && exp <= 15)
        return PackedFloat8(underlying: UInt8(truncatingIfNeeded: (mant << 4) | exp))
    }
    static func + (_ a: PackedFloat8, _ b: PackedFloat8) -> PackedFloat8 {
        let x = a.exp() <= b.exp() ? a : b
        let y = a.exp() <= b.exp() ? b : a
        let mant = (x.mant() >> (y.exp() - x.exp())) + y.mant()
        if mant < 16 { return .of(mant, y.exp()) }
        if y.exp() + 1 < 16 { return .of(mant / 2, y.exp() + 1) }
        return .of(15, 15)
    }
}
func plusAssoc(_ x: PackedFloat8, _ y: PackedFloat8, _ z: PackedFloat8) -> Bool {
    holds()
    return (x + (y + z)).underlying == ((x + y) + z).underlying
}
