import Sound
@export(interface) public func narrow(_ x: UInt32) -> Int { ensuring { (r: Int) in Int.bitWidth == 64 ==> UInt32(r) == x }; return Int(truncatingIfNeeded: x) }
@export(interface) public func round(_ x: Int, _ y: UInt) -> Int { ensuring { (r: Int) in r == x }; return Int(bitPattern: UInt(bitPattern: x) &+ y &- y) }
@export(interface) public func wrong(_ x: Int) -> Int { ensuring { (r: Int) in r == x }; return Int(Int32(truncatingIfNeeded: x)) &+ (Int.bitWidth == 32 ? 1 : 0) }
