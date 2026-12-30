// Contracts for the `sound` verifier, written in the function they describe:
//
//     public mutating func push(_ v: Int32) {
//         require(size < 8)
//         ensuring { size == old(size) + 1 && data[Int(old(size))] == v }
//         data[Int(size)] = v
//         size += 1
//     }
//
// They cost nothing: every function here ignores its argument without evaluating it, and is inlined
// away. `sound` reads the contracts from the source and proves them. Nothing is checked at run time.

/// What the caller must make true. Goes first in the body.
@inlinable @inline(__always) public func require(_ condition: @autoclosure () -> Bool) {}

/// What holds of the result, and of `self` and the inout parameters as the function leaves them.
@inlinable @inline(__always) public func ensuring<Result>(_ condition: (Result) -> Bool) {}
@inlinable @inline(__always) public func ensuring(_ condition: () -> Bool) {}

/// What holds of the error when the function throws, and of `self` and the inout parameters then.
@inlinable @inline(__always) public func throwing<Failure>(_ condition: (Failure) -> Bool) {}

/// This function returns true for every input its `require` allows.
@inlinable @inline(__always) public func holds() {}

/// Holds whenever control gets here.
@inlinable @inline(__always) public func check(_ condition: @autoclosure () -> Bool) {}

/// In `ensuring`: the value of an expression when the function was entered.
@inlinable @inline(__always) public func old<T>(_ value: T) -> T { value }

/// A condition on every value of a type that a verified function receives or returns.
public protocol Invariant {
    var invariant: Bool { get }
}

@inlinable @inline(__always) public func forall(_ range: Range<Int>, _ holds: (Int) -> Bool) -> Bool {
    for i in range where !holds(i) { return false }
    return true
}

@inlinable @inline(__always) public func exists(_ range: Range<Int>, _ holds: (Int) -> Bool) -> Bool {
    for i in range where holds(i) { return true }
    return false
}

precedencegroup Implication {
    associativity: right
    higherThan: TernaryPrecedence
    lowerThan: LogicalDisjunctionPrecedence
}
infix operator ==> : Implication

/// Implication. The right side is evaluated only when the left side is true.
@inlinable @inline(__always) public func ==> (_ a: Bool, _ b: @autoclosure () -> Bool) -> Bool { !a || b() }

@_silgen_name("sound_arbitrary") public func soundArbitrary() -> UInt64

/// Any value at all, another one at each call. Only for a model of the environment: the proof covers
/// every value, and a program that ships with it does not link.
@_alwaysEmitIntoClient @inline(__always) public func arbitrary<T: FixedWidthInteger>() -> T { T(truncatingIfNeeded: soundArbitrary()) }
@_alwaysEmitIntoClient @inline(__always) public func arbitrary() -> Bool { soundArbitrary() & 1 == 1 }
