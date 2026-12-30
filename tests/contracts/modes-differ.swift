// expect: differ between modes
import Sound
#if hasFeature(Embedded)
@export(interface) public func f(_ x: UInt8) -> UInt8 { ensuring { (r: UInt8) in r == x }; return x }
#else
@export(interface) public func g(_ x: UInt8) -> UInt8 { x }
#endif
