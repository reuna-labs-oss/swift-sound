// What the proofs assume about clock.h: a read can fail and can return any time, and an alarm is only
// recorded. The variables are for Proofs.swift, to say what the code did.
import Sound

nonisolated(unsafe) var status: Int32 = 0
nonisolated(unsafe) var seconds: UInt32 = 0
nonisolated(unsafe) var alarms: UInt32 = 0
nonisolated(unsafe) var alarmAt: UInt32 = 0

@_cdecl("clock_read") public func read(_ out: UnsafeMutablePointer<clock_time>) -> Int32 {
    seconds = arbitrary()
    out.pointee = clock_time(seconds: seconds, fraction: arbitrary())
    status = arbitrary()
    return status
}

@_cdecl("clock_alarm") public func alarm(_ at: UInt32) {
    require(status == 0)
    alarms += 1
    alarmAt = at
}

@_silgen_name("model_status") public func modelStatus() -> Int32 { status }
@_silgen_name("model_seconds") public func modelSeconds() -> UInt32 { seconds }
@_silgen_name("model_alarms") public func modelAlarms() -> UInt32 { alarms }
@_silgen_name("model_alarm_at") public func modelAlarmAt() -> UInt32 { alarmAt }
