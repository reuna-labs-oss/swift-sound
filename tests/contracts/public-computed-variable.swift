// expect: seven is a public computed variable
import Sound
public var seven: UInt8 { 7 }
@export(interface) public func f() -> UInt8 { seven }
