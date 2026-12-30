#ifndef GOLDEN_PR03_START_H
#define GOLDEN_PR03_START_H
#include "csr_runtime.h"
#include "slrc610.h"

/* One exclusive antenna lease through mode restoration. The direct
 * adapter checks both halves of the loaded modem before transmitting. */
extern const SlrcMode golden_pr03_radio;
#ifdef GOLDEN_SURVEY
/* The C3410 PR03 startup and scan change only TxEn on register 28h.
 * Do not change clock mode or polarity to borrow the field. */
enum { PR03_DRIVE_OFF=0x87, PR03_DRIVE_ON=0x8f };
#endif
void golden_pr03_bus_lost(void);
bool golden_pr03_register(Octet reg,bool write,Octet *value);
unsigned golden_pr03_window(const Octet *tx,unsigned length,Octet *rx,unsigned capacity);

/* Reference application integration. Use only with the measured PR03 ABI.
 * The application owns its power check, sleep, Bluetooth and update path. */
uint16_t golden_pr03_game_edge(uint16_t *input, uint16_t mode);
uint16_t golden_pr03_game_press(void);
bool golden_pr03_current(uint32_t *ms);
void golden_pr03_light(Octet slot, Cue cue, Octet ring_level);
bool golden_pr03_event(lm_event_code code, LM_EVENT_T *event);
uint16_t *golden_pr03_database(uint16_t *words);
void golden_pr03_reset(void);
void golden_pr03_init(uint16_t reason);
uint16_t golden_pr03_bus_init(void);
uint16_t golden_pr03_reader_init(uint16_t *context);
uint16_t golden_pr03_status_init(void);
void golden_pr03_outputs_init(void);
void golden_pr03_button_init(void);
void golden_pr03_power_reader(uint16_t on);
void golden_pr03_power_lights(uint16_t on);
uint16_t golden_pr03_status_send(uint16_t *data,uint16_t size,uint16_t mode);
void golden_pr03_idle_lights(void);
void golden_pr03_status_mode(uint16_t mode);
uint16_t golden_pr03_dispatch(uint16_t *context);
void golden_pr03_field(uint16_t on);
void golden_pr03_notify(uint16_t *response);
void golden_pr03_empty(Octet *slot, uint16_t *count);
#endif
