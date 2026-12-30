// expect: breaks the invariant of the result: C
import Sound
public struct C: Invariant {
    var n: UInt8
    public var invariant: Bool { n < 9 }
    @export(interface) public init(_ n: UInt8) { self.n = n }
}
