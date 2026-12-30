// expect: core.swift:5: postcondition of f(_:): r > x
import Sound
@export(interface)
public func f(_ x: UInt8) -> UInt8 {
    ensuring { (r: UInt8) in r > x }
    return x | 1
}
