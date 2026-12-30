// expect: old(..) has a meaning only in ensuring
import Sound
@export(interface)
public func f(_ x: inout UInt8) {
    require(old(x) > 4)
    x = 0
}
