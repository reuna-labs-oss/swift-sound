// expect: x already names a parameter
import Sound
@export(interface) public func f(_ x: inout UInt8) -> UInt8 {
    ensuring { (x: UInt8) in x == old(x) }
    x = 0
    return 0
}
