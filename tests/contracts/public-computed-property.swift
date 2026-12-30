// expect: C.twice is a public computed property
import Sound
public struct C {
    var n: UInt8
    public var twice: UInt8 { n * 2 }
    @export(interface) public init() { n = 0 }
}
