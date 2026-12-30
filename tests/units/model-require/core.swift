import Sound
@_silgen_name("dev") func dev(_ x: UInt32) -> UInt32
@export(interface) public func f(_ x: UInt32) -> UInt32 { ensuring { (r: UInt32) in r <= 100 }; return min(dev(x), 100) }
