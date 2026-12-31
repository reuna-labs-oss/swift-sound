// expect: core.swift:3: unsupported or oversized LemmaSwift expression
//@ verify
//@ ensures \result == x + 1
func increment(_ x: UInt32) -> UInt32 { x &+ 1 }
