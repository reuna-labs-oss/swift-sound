// expect: core.swift:3: precondition of half(_:)
import Sound
func half(_ x: UInt8) -> UInt8 { require(x % 2 == 0); return x / 2 }
@export(interface) public func f(_ x: UInt8) -> UInt8 { ensuring { (r: UInt8) in half(r) <= r }; return x }
