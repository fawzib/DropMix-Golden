/* Host-only test declarations for the three existing CSR PIO operations. */
#ifndef GOLDEN_TEST_PIO_H
#define GOLDEN_TEST_PIO_H
#include <stdint.h>
typedef uint32_t uint32;
uint32 PioGetDirs(void);
uint32 PioGets(void);
void PioSets(uint32 mask,uint32 data);
#endif
