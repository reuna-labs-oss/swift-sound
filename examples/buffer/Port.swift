// The device writes any bytes into the buffer, and reports any size, also one that is too large.
import Sound

nonisolated(unsafe) var size: Int = 0
nonisolated(unsafe) var status: Int32 = 0

@_silgen_name("port_size") public func portSize() -> Int { size }
@_silgen_name("port_status") public func portStatus() -> Int32 { status }

@_silgen_name("port_read") public func portRead(_ bytes: UnsafeMutablePointer<UInt8>, _ capacity: Int,
                                                _ reported: UnsafeMutablePointer<Int>) -> Int32 {
    require(capacity >= 1 && capacity <= 4)
    for i in 0..<4 where i < capacity { bytes[i] = arbitrary() }
    size = arbitrary()
    status = arbitrary()
    reported.pointee = size
    return status
}
