import Sound
public enum Bad: Error { case odd, large(UInt8) }
func half(_ x: UInt8) throws(Bad) -> UInt8 { if x % 2 == 1 { throw .odd }; if x > 100 { throw .large(x) }; return x / 2 }
@export(interface) public func quarter(_ x: UInt8) throws(Bad) -> UInt8 {
    ensuring { (r: UInt8) in 4 * r == x }
    throwing { (e: Bad) in if case .large(let n) = e { n == x && x > 100 } else { x % 4 != 0 } }
    return try half(try half(x))
}
@export(interface) public func orZero(_ x: UInt8) -> UInt8 {
    ensuring { (r: UInt8) in r <= 50 }
    do { return try half(x) } catch .odd { return 0 } catch { return 1 }
}
@export(interface) public func attempt(_ x: UInt8) -> UInt8? { ensuring { (r: UInt8?) in (r == nil) == (x % 2 == 1 || x > 100) }; return try? half(x) }
public struct Counter { var n: UInt8
    @export(interface) public mutating func step() throws(Bad) {
        ensuring { n == old(n) + 1 }
        throwing { (_: Bad) in n == old(n) && n == 255 }
        guard n < 255 else { throw .large(n) }
        n += 1
    }
}
@export(interface) public func wrong(_ x: UInt8) throws(Bad) -> UInt8 {
    ensuring { (r: UInt8) in 4 * r == x }
    throwing { (e: Bad) in if case .odd = e { x % 2 == 1 } else { true } }
    return try half(try half(x))
}
