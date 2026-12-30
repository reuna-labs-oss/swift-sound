// expect: core.swift:5:
import Sound
@export(interface)
public func f(_ x: UInt8) -> UInt8 {
    Sound.ensuring { (r: UInt8) in r > x }
    return x
}
