// The caller supplies the policy revisions, trusted time and revocation state.
//@ verify
//@ requires expiry > 0
//@ ensures \result ==> current == reserved && now < expiry && !revoked
//@ ensures current == reserved && now < expiry && !revoked ==> \result
func mayCommit(_ current: UInt64, _ reserved: UInt64, _ now: UInt64, _ expiry: UInt64, _ revoked: Bool) -> Bool {
    return current == reserved && now < expiry && !revoked
}

@export(interface)
public func commitGate(_ current: UInt64, _ reserved: UInt64, _ now: UInt64, _ expiry: UInt64, _ revoked: Bool) -> Bool {
    return mayCommit(current, reserved, now, expiry, revoked)
}
