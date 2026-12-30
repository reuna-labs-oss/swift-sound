import Sound
public struct Flags: OptionSet {
    public let rawValue: UInt8
    @export(interface) public init(rawValue: UInt8) { self.rawValue = rawValue }
    static let read = Flags(rawValue: 1), write = Flags(rawValue: 2), both: Flags = [.read, .write]
}
@export(interface) public func writable(_ f: Flags) -> Bool { ensuring { (r: Bool) in r == (f.rawValue & 2 != 0) }; return f.contains(.write) }
@export(interface) public func grant(_ f: Flags) -> Flags { ensuring { (r: Flags) in r.rawValue == f.rawValue | 3 }; return f.union(.both) }
@export(interface) public func wrong(_ f: Flags) -> Flags { ensuring { (r: Flags) in r == f }; return f.subtracting(.read) }
