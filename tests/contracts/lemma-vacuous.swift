// expect: VACUOUS
//@ verify
//@ requires x == 1
//@ requires x == 2
//@ ensures false
@export(interface)
public func impossible(_ x: UInt32) -> Bool { true }
