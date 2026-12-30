// expect: core.swift:5: require goes at the start
import Sound
public struct C {
    var n: UInt8
    var next: UInt8 { require(n < 9); return n + 1 }
    @export(interface) public func f() -> UInt8 { n < 9 ? next : 0 }
}
