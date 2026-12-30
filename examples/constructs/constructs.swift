// One function per construct the subset allows, chosen for its lowering rather than its use.

public enum Payload { case word(UInt64), pair(UInt32, Bool), small(UInt8), empty }

@export(interface)
public func enumMatch(_ p: Payload) -> UInt64 {
    switch p {
    case .word(let w): return w
    case .pair(let v, true): return UInt64(v)
    case .pair(_, false): return 0
    case .small(let s) where s > 100: return 100
    case .small(let s): return UInt64(s)
    case .empty: return 7
    }
}

@export(interface)
public func enumMake(_ k: UInt8, _ w: UInt64) -> Payload {
    switch k {
    case 0: return .word(w)
    case 1: return .pair(UInt32(truncatingIfNeeded: w), w > 9)
    case 2: return .small(UInt8(truncatingIfNeeded: w))
    default: return .empty
    }
}

@export(interface)
public func optionalChain(_ a: UInt32?, _ b: UInt32?) -> UInt32 {
    if let a, let b { return a ^ b }
    if let a { return a }
    return b ?? 5
}

@export(interface)
public func signed(_ a: Int32, _ b: Int32) -> Int32 {
    let (r, o) = a.addingReportingOverflow(b)
    if o { return a < 0 ? Int32.min : Int32.max }
    return r
}

@export(interface)
public func checkedDiv(_ a: UInt32, _ b: UInt32) -> UInt32 { b == 0 ? 0 : a / b }

@export(interface)
public func bits(_ a: UInt32, _ n: UInt32) -> UInt32 { (a << (n & 31)) | (a >> ((32 &- n) & 31)) }

public struct Window {
    var base: UInt64
    var seen: InlineArray<8, Bool>

    /// Accepts each sequence number in [base, base + 8) once.
    mutating func take(_ seq: UInt64) -> Bool {
        if seq < base { return false }
        let off = seq - base
        if off >= 8 { return false }
        let i = Int(off)
        if seen[i] { return false }
        seen[i] = true
        return true
    }
}

@export(interface)
public func windowTake(_ w: Window, _ seq: UInt64) -> (Window, Bool) {
    var n = w
    let ok = n.take(seq)
    return (n, ok)
}

@inline(never)
func clampByte(_ x: UInt32) -> UInt32 { x > 255 ? 255 : x }

/// A bounded loop with a data-dependent count, a call that stays a call, and an early exit.
@export(interface)
public func loopSum(_ v: InlineArray<8, UInt32>, _ n: UInt32) -> UInt32 {
    var s: UInt32 = 0
    var i: UInt32 = 0
    while i < n {
        if i == 8 { break }
        s += clampByte(v[Int(i)])
        i += 1
    }
    return s
}

// ---------------------------------------------------------------- nesting, for the harness as well
public enum Unit: UInt8 { case metre = 5, foot = 9 }

public struct Reading {
    var raw: Int16
    var unit: Unit?
    var pair: (lo: UInt8, hi: Bool)
}

public enum Verdict { case ok(Reading), bad(code: Int8, Unit), none }

public struct Batch {
    var items: InlineArray<3, Reading>
    var flags: InlineArray<3, Bool>
}

/// Structs in arrays in structs, an optional enum, a tuple field, a struct payload.
@export(interface)
public func judge(_ b: Batch, at i: UInt8) -> Verdict {
    if i >= 3 { return .none }
    let r = b.items[Int(i)]
    if !b.flags[Int(i)] { return .none }
    guard let u = r.unit else { return .bad(code: -1, .metre) }
    if u == .foot && r.raw < 0 { return .bad(code: r.pair.hi ? 2 : 1, u) }
    return .ok(r)
}

/// Two results: the return value and an inout parameter.
@export(interface)
public func swapIn(_ b: inout Batch, _ r: Reading, slot i: UInt8) -> Reading? {
    if i >= 3 { return nil }
    let old = b.items[Int(i)]
    b.items[Int(i)] = r
    b.flags[Int(i)] = true
    return old
}
