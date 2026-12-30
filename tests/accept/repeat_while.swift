import Sound
@export(interface) public func digits(_ x: UInt8) -> UInt8 {
    ensuring { (r: UInt8) in r == (x > 99 ? 3 : x > 9 ? 2 : 1) }
    var x = x, n: UInt8 = 0
    repeat { x /= 10; n += 1 } while x > 0
    return n
}
@export(interface) public func wrong(_ x: UInt8) -> UInt8 {
    ensuring { (r: UInt8) in r == (x > 99 ? 3 : x > 9 ? 2 : 0) }
    var x = x, n: UInt8 = 0
    repeat { x /= 10; n += 1 } while x > 0
    return n
}
