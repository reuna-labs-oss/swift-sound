// expect: core.swift:3: postcondition of f(_:)
import Sound
@export(interface) public func f(_ x: UInt16) -> Bool { holds(); return x != 4711 }
