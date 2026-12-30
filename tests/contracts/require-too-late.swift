// expect: core.swift:6: require goes at the start
import Sound
@export(interface)
public func f(_ x: UInt8) -> UInt8 {
    let y = x &+ 1
    require(y > 4)
    return y - 1
}
