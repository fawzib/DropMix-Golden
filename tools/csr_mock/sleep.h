#ifndef GOLDEN_MOCK_SLEEP_H
#define GOLDEN_MOCK_SLEEP_H
/* Host-only values. The A05 compilation checks the actual enum. */
typedef enum { sleep_state_cold_powerup, sleep_state_warm_powerup,
               sleep_state_dormant, sleep_state_hibernate,
               sleep_state_warm_reset } sleep_state;
#endif
