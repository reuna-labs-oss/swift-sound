// Ported from Stainless, frontends/benchmarks/verification/valid. Scala's Int wraps and Swift's traps,
// so where a program relies on wrapping it uses &+ here; everywhere else the absence of overflow is
// proved too.
import Sound

// ---- BitsTricks

@export(interface)
public func bitAt(_ x: Int32, _ n: Int32) -> Bool {
    require(n >= 0 && n < 32)
    return (x >> n) & 1 == 1
}

@export(interface)
public func isEven(_ x: Int32) -> Bool {
    ensuring { (r: Bool) in r == (x % 2 == 0) }
    return x & 1 == 0
}

@export(interface)
public func isNegative(_ x: Int32) -> Bool {
    ensuring { (b: Bool) in b == (x < 0) }
    return UInt32(bitPattern: x) >> 31 == 1
}

@export(interface)
public func isBitNSet(_ x: Int32, _ n: Int32) -> Int32 {
    require(n >= 0 && n < 32)
    return x & (1 << n)
}

@export(interface)
public func testBitSet1() -> Int32 {
    ensuring { (r: Int32) in r != 0 }
    return isBitNSet(122, 3)
}

@export(interface)
public func testBitSet2() -> Int32 {
    ensuring { (r: Int32) in r == 0 }
    return isBitNSet(-33, 5)
}

@export(interface)
public func setBitN(_ x: Int32, _ n: Int32) -> Int32 {
    require(n >= 0 && n < 32)
    ensuring { (res: Int32) in isBitNSet(res, n) != 0 }
    return x | (1 << n)
}

@export(interface)
public func toggleBitN(_ x: Int32, _ n: Int32) -> Int32 {
    require(n >= 0 && n < 32)
    ensuring { (res: Int32) in isBitNSet(x, n) != 0 ? isBitNSet(res, n) == 0 : isBitNSet(res, n) != 0 }
    return x ^ (1 << n)
}

@export(interface)
public func checkDoubleXor(_ x: Int32, _ y: Int32) -> Int32 {
    ensuring { (res: Int32) in res == y }
    return x ^ y ^ x
}

// ---- BitsTricksSlow. Upstream's recursive specifications are loops here.

@export(interface)
public func turnOffRightmostOne(_ x: Int32) -> Int32 {
    ensuring { (r: Int32) in r == turnOffRightmostOneSlow(x) }
    return x & (x &- 1)
}

func turnOffRightmostOneSlow(_ x: Int32) -> Int32 {
    var i: Int32 = 0
    while i < 32 {
        if bitAt(x, i) { return toggleBitN(x, i) }
        i += 1
    }
    return x
}

func rightPropagateRightmostOne(_ x: Int32) -> Int32 { x | (x &- 1) }

@export(interface)
public func property1(_ x: Int32) -> Bool {
    holds()
    let y = rightPropagateRightmostOne(x)
    return y == rightPropagateRightmostOne(y)
}

@export(interface)
public func rotateLeft(_ x: Int32, _ n: Int32) -> Int32 {
    require(n >= 0 && n < 32)
    ensuring { (res: Int32) in forall(0..<32) { i in bitAt(x, Int32(i)) == bitAt(res, (Int32(i) + n) % 32) } }
    let front = Int32(bitPattern: UInt32(bitPattern: x) >> (32 - n))
    return (x << n) | front
}

@export(interface)
public func safeMean(_ x: Int32, _ y: Int32) -> Int32 {
    if x >= 0 && y <= 0 || x <= 0 && y >= 0 { return (x + y) / 2 }
    if x >= 0 && x <= y { return x + (y - x) / 2 }
    if x >= 0 && y <= x { return y + (x - y) / 2 }
    if x <= 0 && x <= y { return y + (x - y) / 2 }
    return x + (y - x) / 2
}

@export(interface)
public func magicMean(_ x: Int32, _ y: Int32) -> Int32 {
    ensuring { (res: Int32) in res == safeMean(x, y) }
    let t = (x & y) &+ ((x ^ y) >> 1)
    return t &+ (Int32(bitPattern: UInt32(bitPattern: t) >> 31) & (x ^ y))
}

// ---- Mean

@export(interface)
public func mean(_ x: Int32, _ y: Int32) -> Int32 {
    require(x <= y && x >= 0 && y >= 0)
    ensuring { (m: Int32) in m >= x && m <= y }
    return x + (y - x) / 2
}

// ---- BooleanOps, without Scala's side effects inside operands

func toInt(_ b: Bool) -> Int32 { b ? 1 : 0 }

func toBool(_ x: Int32) -> Bool {
    require(x == 0 || x == 1)
    return x == 1
}

@export(interface)
public func and(_ b: Bool, _ d: Bool) -> Bool {
    ensuring { (res: Bool) in res == (b && d) && res == toBool(toInt(b) & toInt(d)) }
    return b && d
}

@export(interface)
public func or(_ b: Bool, _ d: Bool) -> Bool {
    ensuring { (res: Bool) in res == (b || d) && res == toBool(toInt(b) | toInt(d)) }
    return b || d
}

@export(interface)
public func xor(_ b: Bool, _ d: Bool) -> Bool {
    ensuring { (res: Bool) in res == (b != d) && res == toBool(toInt(b) ^ toInt(d)) }
    return b != d
}

// ---- Bytes

func byteTest(_ b: Int8) -> Int32 {
    require(b % 2 != 0)
    return b > 0 ? 0 : 1
}

func byteFun() -> Bool { holds(); return byteTest(127) == 0 }

func byteBar(_ x: Int32) -> Int32 {
    require(x < 128)
    return x
}

func byteGun(_ b: Int8) -> Int32 {
    check(b >= -128 && b <= 127)
    return byteBar(Int32(b))
}

func byteHun(_ i: Int32) -> Int32 { byteBar(Int32(Int8(truncatingIfNeeded: i))) }

@export(interface)
public func byteIun(_ b: Int8, _ c: Int8) -> Int32 {
    ensuring { (res: Int32) in -256 <= res && res <= 254 }
    return Int32(b) + Int32(c)
}

// ---- Longs

func pow2(_ y: Int64) -> Int64 {
    require(y >= 0 && y < 32)
    var r: Int64 = 1, i: Int64 = 0
    while i < y { r *= 2; i += 1 }
    return r
}

@export(interface)
public func longGun(_ i: Int8, _ j: Int32) -> Int64 {
    require(0 <= j && j < 32)
    ensuring { (res: Int64) in pow2(Int64(j)) * Int64(i) == res }
    return Int64(i) << j
}

// ---- ShiftAmountModulo. Scala's << is Swift's &<<.

@export(interface)
public func intShifts(_ x: Int32, _ n: Int32) {
    check(x &<< n == x &<< (n & 31))
    check(x &>> n == x &>> (n & 31))
}

@export(interface)
public func intExamples(_ n: Int32) {
    require(n == 33)
    check(Int32(1) &<< n == 2)
    check(Int32(1) &<< (n - 1) == 1)
    check(Int32(1) &<< -n == Int32.min)
    check(Int32.min &>> n == Int32.min / 2)
}

// ---- PackedFloat8: four bits of mantissa, four of exponent

public struct PackedFloat8 {
    let underlying: UInt8

    @export(interface)
    public func mant() -> Int32 { Int32(underlying >> 4) }

    @export(interface)
    public func exp() -> Int32 { Int32(underlying & 0xF) }

    @export(interface)
    public static func of(_ mant: Int32, _ exp: Int32) -> PackedFloat8 {
        require(0 <= mant && mant <= 15)
        require(0 <= exp && exp <= 15)
        ensuring { (res: PackedFloat8) in res.mant() == mant && res.exp() == exp }
        return PackedFloat8(underlying: UInt8(truncatingIfNeeded: (mant << 4) | exp))
    }

    @export(interface)
    public static func + (_ a: PackedFloat8, _ b: PackedFloat8) -> PackedFloat8 {
        let x = a.exp() <= b.exp() ? a : b
        let y = a.exp() <= b.exp() ? b : a
        let shift = y.exp() - x.exp()
        let mant = (x.mant() >> shift) + y.mant()
        if mant < 16 { return .of(mant, y.exp()) }
        if y.exp() + 1 < 16 { return .of(mant / 2, y.exp() + 1) }
        return .of(15, 15)
    }
}

@export(interface)
public func plusComm(_ x: PackedFloat8, _ y: PackedFloat8) -> Bool {
    holds()
    return (x + y).underlying == (y + x).underlying
}
