// expect: in a condition of the contract itself
import Sound
@export(interface) public func f(_ x: UInt8, _ y: UInt8) -> UInt8 {
    ensuring { (r: UInt8) in x + y >= r }
    return x
}
