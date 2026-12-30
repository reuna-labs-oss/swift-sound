import Sound
@export(interface) public func f(_ i: Int) -> UInt8 { require(i >= 0); let a: [UInt8] = [1, 2, 3]; return a[i] }
