import Sound
import Synchronization
@export(interface) public func f(_ x: UInt32) -> UInt32 { let a = Atomic<UInt32>(x); return a.load(ordering: .relaxed) }
