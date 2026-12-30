// expect: invariant-breaks-a-precondition.swift:3: precondition of half(_:)
import Sound
func half(_ x: UInt8) -> UInt8 { require(x % 2 == 0); return x / 2 }
public struct C: Invariant {
    var n: UInt8
    public var invariant: Bool { half(n) < 9 }
    @export(interface) public func f() -> UInt8 { n }
}
