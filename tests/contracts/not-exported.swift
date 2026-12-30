// expect: needs @export(interface)
import Sound
public func f(_ x: UInt8) -> UInt8 { ensuring { (r: UInt8) in r == x }; return x }
