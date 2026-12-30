import Sound
func scaled(_ x: UInt8, by k: UInt16 = 3) -> UInt16 { UInt16(x) * k }
@export(interface) public func triple(_ x: UInt8) -> UInt16 { require(x < 200); ensuring { (r: UInt16) in r == 3 * UInt16(x) }; return scaled(x) }
@export(interface) public func wrong(_ x: UInt8) -> UInt16 { ensuring { (r: UInt16) in r == 2 * UInt16(x) }; return scaled(x) }
