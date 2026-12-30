// Ported from Stainless, frontends/benchmarks/{imperative,verification}/valid. An Array of any length
// is an InlineArray of 8 with a count here.
import Sound

// ---- OldThis1, OldThis3

public struct A {
    var x: Int32

    @export(interface)
    public mutating func add(_ y: Int32) {
        ensuring { x == old(self).x &+ y }
        x &+= y
    }

    @export(interface)
    public mutating func addNothing(_ b: Int32) {
        ensuring { x == old(self).x }
        _ = x &+ b
    }
}

// ---- ReallocatedInNestedLoops, with a fixed capacity in place of the reallocation

public struct Buffer: Invariant {
    var arr: InlineArray<8, Int32>
    var n: Int32

    public var invariant: Bool { 0 <= n && n <= 8 }

    @export(interface)
    public init() {
        arr = .init(repeating: 0)
        n = 0
    }

    @export(interface)
    public func size() -> Int32 { n }

    @export(interface)
    public mutating func push(_ x: Int32) {
        require(n < 8)
        ensuring { size() == old(size()) + 1 }
        arr[Int(n)] = x
        n += 1
    }

    @export(interface)
    public mutating func pop() -> Int32 {
        require(n > 0)
        ensuring { size() == old(self).size() - 1 }
        n -= 1
        return arr[Int(n)]
    }
}

@export(interface)
public func pushTwice(_ b: inout Buffer, _ x: Int32) {
    require(b.size() <= 6)
    ensuring { b.size() == old(b).size() + 2 }
    let s0 = b.size()
    var j: Int32 = 0
    while j < 2 {
        b.push(x)
        j += 1
        check(b.size() == s0 + j)
    }
}

@export(interface)
public func take(_ b: inout Buffer) -> Int32 {
    require(b.size() > 0)
    ensuring { b.size() == old(b.size()) - 1 }
    return b.pop()
}

@export(interface)
public func run(_ b: inout Buffer, _ n: Int32) {
    require(0 <= n && n < 7 && b.size() == 1)
    ensuring { b.size() == 1 + n }
    var k: Int32 = 0
    while k < n {
        let x = take(&b)
        pushTwice(&b, x)
        k += 1
    }
}

// ---- BinarySearch, as a loop

@export(interface)
public func search(_ arr: InlineArray<8, Int32>, _ length: Int32, _ x: Int32, _ from: Int32, _ to: Int32) -> Bool {
    require(0 <= length && length <= 8)
    require(0 <= from && to < length && from <= to + 1)
    var lo = from, hi = to
    while lo <= hi {
        check(0 <= lo && hi < length)
        let i = lo + (hi - lo) / 2
        let y = arr[Int(i)]
        if x == y { return true }
        if x < y { hi = i - 1 } else { lo = i + 1 }
    }
    return false
}

// ---- FindIndex

func contains(_ a: InlineArray<8, Int32>, _ t: Int32) -> Bool { exists(0..<8) { i in a[i] == t } }

@export(interface)
public func findIndex(_ a: InlineArray<8, Int32>, _ t: Int32) -> Int {
    require(contains(a, t))
    ensuring { (r: Int) in a[r] == t && forall(0..<r) { i in a[i] != t } }
    var i = 0
    while i < 8 {
        if a[i] == t { return i }
        i += 1
    }
    check(false)
    return 0
}

func testFindIndex() {
    let a: InlineArray<8, Int32> = [0, 100, 200, 250, 0, 100, 200, 250]
    check(findIndex(a, 0) == 0)
    check(findIndex(a, 100) == 1)
    check(findIndex(a, 200) == 2)
    check(findIndex(a, 250) == 3)
}

// ---- CellSwap. Swift refuses upstream's swap(c1, c1): two inout arguments may not overlap.

@export(interface)
public func swapCells(_ a: inout Int32, _ b: inout Int32) {
    ensuring { a == old(b) && b == old(a) }
    let t = a
    a = b
    b = t
}

func testSwap() {
    var c1: Int32 = 1, c2: Int32 = 2
    swapCells(&c1, &c2)
    check(c1 == 2)
    check(c2 == 1)
    c1 = 42
    swapCells(&c1, &c2)
    check(c1 == 1)
    check(c2 == 42)
}

// ---- StateMachine

public enum State { case a, b }
public enum Letter { case l1, l2 }

@export(interface)
public func next(_ s: State, _ l: Letter) -> State? {
    switch (s, l) {
    case (.a, .l1): return .a
    case (.a, .l2): return .b
    case (.b, .l2): return .a
    default: return nil
    }
}

@export(interface)
public func accepts(_ word: InlineArray<6, Letter>, _ length: Int) -> Bool {
    require(0 <= length && length <= 6)
    var s = State.a, i = 0
    while i < length {
        guard let t = next(s, word[i]) else { return false }
        s = t
        i += 1
    }
    return s == .b
}

func testMachine() {
    check(accepts([.l1, .l1, .l2, .l2, .l1, .l2], 6))
    check(!accepts([.l1, .l1, .l2, .l1, .l2, .l1], 5))
}

// ---- PreInSpecs

func f(_ i: Int32) -> Bool {
    require(i >= 0)
    return i > 0
}

func g(_ i: Int32) -> Bool {
    require(i > 0)
    holds()
    return i >= -1
}

@export(interface)
public func invoke(_ i: Int32) -> Int32 {
    require(i < Int32.max)
    require(i == 0 || i > 0 && f(i - 1))
    ensuring { (_: Int32) in g(i + 1) }
    return i + 1
}
