//@ verify
//@ ensures \result == allowed
func decide(_ allowed: Bool) -> Bool { allowed }

@export(interface)
public func gate(_ revoked: Bool) -> Bool { decide(!revoked) }
