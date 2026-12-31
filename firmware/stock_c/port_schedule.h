#ifndef PR03_PORT_SCHEDULE_H
#define PR03_PORT_SCHEDULE_H
#include "ports.h"

typedef struct {
    word before[26];
    word port;
    word reserved[2];
} ScheduleWindow;

typedef struct {
    word type, mode_id, phase, interval, latency, timeout, anchor;
    word payload[15];
} PortSchedule;

#ifndef PR03_ROM_RETURN_29
#define PR03_ROM_RETURN_29
extern void rom_return_29(void);
#endif

void schedule_port(word a, word b, volatile ScheduleWindow frame); /* 3377 */
#endif
