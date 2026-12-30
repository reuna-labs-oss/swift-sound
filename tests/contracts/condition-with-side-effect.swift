// expect: does not compile
import Sound
public struct C {
    var n: UInt8
    mutating func bump() -> Bool { n = 0; return true }
    @export(interface)
    public mutating func f() {
        require(bump())
        ensuring { n == 1 }
        n = 1
    }
}
