// expect: core.swift:6: check in f(_:): y != 130
import Sound
@export(interface) public func f(_ x: UInt8) -> UInt8 {
    let y = x / 2 + 3
    if x > 250 {
        check(y != 130)
    }
    return y
}
