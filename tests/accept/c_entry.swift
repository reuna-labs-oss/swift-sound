import Sound
@_cdecl("uart_parity") public func parity(_ x: UInt8) -> UInt8 { ensuring { (r: UInt8) in r == UInt8(truncatingIfNeeded: x.nonzeroBitCount) & 1 }; var p = x ^ (x >> 4); p ^= p >> 2; p ^= p >> 1; return p & 1 }
@_cdecl("uart_wrong") public func wrong(_ x: UInt8, _ y: Int32) -> Int32 { ensuring { (r: Int32) in r >= 0 }; return y & Int32(x) | (y >> 31) }
