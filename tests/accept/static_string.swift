import Sound
@export(interface) public func length() -> Int { ensuring { (r: Int) in r == 5 }; let s: StaticString = "sound"; return s.utf8CodeUnitCount }
@export(interface) public func wrong(_ x: UInt8) -> UInt8 { ensuring { (r: UInt8) in r > 3 }; precondition(x < 255 || true, "not reached"); return x }
