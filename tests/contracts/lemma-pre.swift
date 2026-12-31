// expect: core.swift:3: precondition of mustBeLive(_:): expiry > 0
//@ verify
//@ requires expiry > 0
//@ ensures \result
func mustBeLive(_ expiry: UInt64) -> Bool { expiry > 0 }

//@ verify
//@ ensures \result == (now > 0)
@export(interface)
public func badCaller(_ now: UInt64) -> Bool { mustBeLive(now) }
