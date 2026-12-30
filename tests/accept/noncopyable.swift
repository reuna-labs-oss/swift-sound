import Sound
struct Token: ~Copyable {
    private let id: UInt8
    init(_ id: UInt8) { self.id = id }
    consuming func redeem() -> UInt8 { id }
    borrowing func peek() -> UInt8 { id }
}
@export(interface) public func spend(_ x: UInt8) -> UInt8 { ensuring { (r: UInt8) in r == x }; let t = Token(x); return t.redeem() }
@export(interface) public func wrong(_ x: UInt8) -> UInt8 { ensuring { (r: UInt8) in r == 0 }; let t = Token(x); return t.peek() }
