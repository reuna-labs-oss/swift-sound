// An authorization decision. `decode` is the only way raw bytes become a `Role`: an out-of-range
// enum tag is undefined behaviour in Swift, so bytes must never be reinterpreted as an enum.
//
// `@export(interface)` is required on every proved function: without it an Embedded client that
// imports this module gets its own re-optimized copy of the body, and the proved one never runs.

public enum Role: UInt8 { case none = 0, reader = 1, admin = 2 }

public enum Decision { case deny(reason: UInt8), allow(level: UInt8) }

public struct Request {
    public var role: Role
    public var level: UInt8
    public var expires: UInt64
    public var revoked: Bool

    public init(role: Role, level: UInt8, expires: UInt64, revoked: Bool) {
        self.role = role
        self.level = level
        self.expires = expires
        self.revoked = revoked
    }
}

@export(interface)
public func decide(_ r: Request, now: UInt64) -> Decision {
    if r.revoked { return .deny(reason: 1) }
    guard now < r.expires else { return .deny(reason: 2) }
    switch r.role {
    case .none: return .deny(reason: 3)
    case .reader: return r.level <= 1 ? .allow(level: r.level) : .deny(reason: 4)
    case .admin: return r.level <= 9 ? .allow(level: r.level + 1) : .deny(reason: 4)
    }
}

@export(interface)
public func decode(_ raw: UInt8) -> Role {
    switch raw {
    case 1: return .reader
    case 2: return .admin
    default: return .none
    }
}
