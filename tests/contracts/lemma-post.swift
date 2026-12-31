// expect: core.swift:4: postcondition of accepts(_:): \result ==> now < 42
//@ verify
//@ ensures now < 42 ==> \result
//@ ensures \result ==> now < 42
@export(interface)
public func accepts(_ now: UInt64) -> Bool { now <= 42 }
