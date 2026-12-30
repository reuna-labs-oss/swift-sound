// expect: does not compile
import Sound
@export(interface) public func f(_ x: UInt8) -> UInt8 {
    ensuring { (r: UInt16) in r > 0 }
    return x
}
