#ifndef PR03_TEMPERATURE_H
#define PR03_TEMPERATURE_H
#include "radio_callbacks.h"

typedef struct {
    word prior[8], reference, resume;
} ThermalWindow;

typedef struct { int temperature, value; } CalibrationPoint;

extern word sensor_offset; /* 6d81 */
extern volatile word sensor_control; /* f992 */
extern int temperature_offset; /* 9fbe */
extern int temperature; /* 9445 */
extern int radio_temperature; /* 6f85 */
extern int calibration_temperature; /* 6f86 */
extern volatile word radio_hold; /* f035 */
extern volatile int trim_delta; /* f68d */
extern volatile word trim_mode; /* f650 */
extern word trim_enable; /* 9b99 */
extern int base_calibration; /* 9f88 */
#define SENSOR_TEMP (*(volatile int *)&temperature)
/* The five calibration pairs start at word 64 in the table. */
#define TRIM_POINT(k) ((CalibrationPoint *)(0x9f84u + ((32 + (k)) << 1)))
#define TRIM_CURVE ((CalibrationPoint *)0x9f84 + 32)

#ifndef PR03_ROM_RETURN_10_TEMPERATURE
#define PR03_ROM_RETURN_10_TEMPERATURE
extern void rom_return_10_temperature(void);
#endif
void measure_temperature(word a, word b, volatile ThermalWindow frame); /* 3e1f */
#endif
