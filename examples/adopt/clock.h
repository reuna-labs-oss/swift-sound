#pragma once
#include <stdint.h>
struct clock_time { uint32_t seconds; uint16_t fraction; /* 1/1024 s */ };
int32_t clock_read(struct clock_time *out);
void clock_alarm(uint32_t seconds);
