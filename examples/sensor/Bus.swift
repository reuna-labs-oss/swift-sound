// What the proofs assume about the device: any register reads as anything, and the control register
// accepts two bits.
import Sound

@_silgen_name("bus_read") public func busRead(_ register: UInt8) -> UInt32 {
    require(register & 3 == 0 && register < 0x10)
    return arbitrary()
}

@_silgen_name("bus_write") public func busWrite(_ register: UInt8, _ value: UInt32) {
    require(register == 0x08)
    require(value & ~3 == 0)
}
