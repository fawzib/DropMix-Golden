/* Host test declarations only. CSR's timer header includes its time API. */
#ifndef GOLDEN_TEST_TIMER_H
#define GOLDEN_TEST_TIMER_H
#include <stdbool.h>
#include <stdint.h>
#include <gatt.h>
typedef uint32_t uint32;
typedef uint16 timer_id;
typedef void (*timer_callback_arg)(timer_id);
#define TIMER_INVALID 0
#define MILLISECOND ((uint32)1000)
uint32 TimeGet48(uint16 *high);
timer_id TimerCreate(uint32 delay, bool relative, timer_callback_arg callback);
void TimerDelete(timer_id id);
#endif
