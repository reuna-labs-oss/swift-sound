// expect: postcondition of g(_:)
import Sound
private func g(_ x: UInt8) -> UInt8 { ensuring { (r: UInt8) in r == 7 }; return x }
@export(interface) public func f(_ x: UInt8) -> UInt8 { g(x) }
