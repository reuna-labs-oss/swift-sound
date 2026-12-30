import Sound
@export(interface) public func f(_ x: UInt32) -> UInt32 { ensuring { (r: UInt32) in true }; return arbitrary() }
