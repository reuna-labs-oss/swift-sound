// expect: breaks the invariant of the result: E
import Sound
public struct C: Invariant { var n: UInt8; public var invariant: Bool { n < 9 } }
public enum E { case none, some(InlineArray<2, C>?, UInt8) }
@export(interface) public func f(_ c: C, _ x: UInt8) -> E {
    if x == 77 { return .some([c, C(n: x)], 0) }
    return .some([c, c], x)
}
