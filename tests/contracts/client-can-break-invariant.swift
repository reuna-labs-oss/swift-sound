// expect: C.n can be set by a client
import Sound
public struct C: Invariant {
    public var n: UInt8
    public var invariant: Bool { n < 9 }
    @export(interface) public init() { n = 0 }
}
