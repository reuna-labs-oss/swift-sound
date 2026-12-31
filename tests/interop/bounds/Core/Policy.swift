//@ verify
//@ requires lower <= upper
//@ ensures lower <= \result && \result <= upper
//@ ensures value < lower ==> \result == lower
//@ ensures value > upper ==> \result == upper
//@ ensures lower <= value && value <= upper ==> \result == value
func clamp(_ value: UInt32, _ lower: UInt32, _ upper: UInt32) -> UInt32 {
    if value < lower { return lower }
    if value > upper { return upper }
    return value
}

@export(interface)
public func bounded(_ value: UInt32, _ lower: UInt32, _ upper: UInt32) -> UInt32 {
    return clamp(value, lower, upper)
}

//@ verify
//@ ensures \result <==> !revoked && (member || delegate)
func allowed(_ member: Bool, _ delegate: Bool, _ revoked: Bool) -> Bool {
    return (delegate || member) && !revoked
}

@export(interface)
public func canUse(_ member: Bool, _ delegate: Bool, _ revoked: Bool) -> Bool {
    return allowed(member, delegate, revoked)
}
