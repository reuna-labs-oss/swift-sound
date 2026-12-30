// Not part of the program. A proof file can use what is private in the sources.
import Sound

@_silgen_name("model_status") func modelStatus() -> Int32
@_silgen_name("model_seconds") func modelSeconds() -> UInt32
@_silgen_name("model_alarms") func modelAlarms() -> UInt32
@_silgen_name("model_alarm_at") func modelAlarmAt() -> UInt32

func nowIsWhatTheClockSaid() -> Instant? {
    ensuring { (r: Instant?) in r == nil || (modelStatus() == 0 && r!.seconds == modelSeconds()) }
    return Timer.now()
}

/// Either one alarm, a period from now, or nothing at all.
func startSetsOneAlarm(_ t: inout Timer) -> Bool {
    ensuring { (r: Bool) in
        r ? modelAlarms() == 1 && modelAlarmAt() == modelSeconds() + t.period && t.due!.seconds == modelAlarmAt()
          : modelAlarms() == 0 && t.due?.ticks == old(t.due?.ticks)
    }
    return t.start()
}
