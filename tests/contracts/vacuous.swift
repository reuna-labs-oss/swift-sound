// expect: VACUOUS
import Sound
@export(interface)
public func f(_ x: UInt8) -> UInt8 {
    require(x > 4)
    require(x < 4)
    ensuring { (r: UInt8) in r == 9 }
    return x
}
