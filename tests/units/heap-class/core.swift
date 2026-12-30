import Sound
final class C { var x: UInt8 = 0 }
@export(interface) public func f(_ x: UInt8) -> UInt8 { let c = C(); c.x = x; return c.x }
