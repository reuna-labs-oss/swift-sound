// expect: does not compile
import Sound
public struct C {
    var n: UInt8
    @export(interface)
    public mutating func f() {
        ensuring { n = 1; return true }
        ensuring { n == 1 }
        n = 2
    }
}
