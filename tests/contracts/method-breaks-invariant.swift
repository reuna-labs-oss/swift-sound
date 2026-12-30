// expect: breaks the invariant of self: C
import Sound
public struct C: Invariant {
    var n: UInt8
    public var invariant: Bool { n < 9 }
    @export(interface) public mutating func f() { n += 1 }
}
