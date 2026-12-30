// expect: a trap
import Sound
@export(interface) public func f(_ x: UInt8, _ y: UInt8) -> UInt8 {
    require(y != 1)
    return x / y
}
