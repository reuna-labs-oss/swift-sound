import Sound
extension UInt16 {
    func swapped() -> UInt16 { (self << 8) | (self >> 8) }
}
public struct Pair { var a: UInt8, b: UInt8 }
extension Pair {
    @export(interface) public mutating func exchange() { ensuring { a == old(b) && b == old(a) }; (a, b) = (b, a) }
    @export(interface) public mutating func wrong() { ensuring { a == old(b) }; b = a }
}
@export(interface) public func twice(_ x: UInt16) -> UInt16 { ensuring { (r: UInt16) in r == x }; return x.swapped().swapped() }
