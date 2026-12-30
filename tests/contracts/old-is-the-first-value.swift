// expect: core.swift:7: postcondition of C.f(): total() == old(self.total())
import Sound
public struct C {
    var a: UInt8, b: UInt8
    func total() -> UInt16 { UInt16(a) + UInt16(b) }
    @export(interface) public mutating func f() {
        ensuring { total() == old(self.total()) }
        a = b
    }
}
