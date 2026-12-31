#ifndef PR03_SETTINGS_H
#define PR03_SETTINGS_H
#include "board.h"

#include "link.h"

extern word timer_slots[]; /* 6598 */
extern word update_pending; /* 6cc1 */
typedef struct { word value, rest[14]; } InitValue;
extern InitValue initial_value[]; /* 6da1 */
typedef struct { word header[3], ready; } CompleteEvent;
typedef struct { word type, bytes[3], high; } PeerAddress;
extern void rom_TimerInit(word count, word *slots);
extern void rom_GattInstallServerWrite(void);
extern void rom_GattAddDatabaseReq(word count, word *data);
extern void rom_SMInit(word setting);
extern void rom_SMSetIOCapabilities(word kind);
extern void rom_SMPrivacyRegenerateAddress(unsigned long delay);
word is_resolvable_address(PeerAddress *address); /* 0aba */
word set_peer_flag(word *peer, word value); /* 3290 */
typedef struct { word address[5]; } LinkAddress;
extern LinkAddress active_peer; /* 6df1 */
typedef struct { word type; LinkAddress peer; word status; } PairResult;

#endif
