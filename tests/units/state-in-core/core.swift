import Sound
nonisolated(unsafe) var n: UInt32 = 0
@_silgen_name("dev") func dev(_ x: UInt32) -> UInt32
@export(interface) public func f(_ x: UInt32) -> UInt32 { ensuring { (r: UInt32) in r <= 100 }; n &+= dev(x); return min(n, 100) }
