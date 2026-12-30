import Sound
@export(interface) public func f(_ x: UInt8, _ i: Int) -> UInt8 { require(i >= 0 && i < 2); var a = [x]; a.append(x); return a[i] }
