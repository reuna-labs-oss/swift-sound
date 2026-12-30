// expect: core.swift:3: precondition of half(_:): x % 2 == 0
import Sound
func half(_ x: UInt8) -> UInt8 { require(x % 2 == 0); return x / 2 }
func middle(_ x: UInt8) -> UInt8 { require(x != 1); return x == 200 ? 0 : half(x) }
@export(interface) public func f(_ x: UInt8) -> UInt8 { middle(x == 1 ? 2 : x) }
