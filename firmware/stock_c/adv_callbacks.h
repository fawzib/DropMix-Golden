#ifndef PR03_ADV_CALLBACKS_H
#define PR03_ADV_CALLBACKS_H
#include "radio_callbacks.h"

typedef struct { word data[4]; } AdvAddress;
typedef struct {
    word prior[14];
    word channel;
    word unused[2];
    word primary, secondary;
    AdvAddress *address;
} AdvWindow;

extern word advert_type; /* 975f */
extern word advert_secondary; /* 9762 */
extern word advert_primary; /* 9763 */
extern AdvAddress advert_address; /* 9764 */
extern word advert_queue; /* a1b7 */
extern volatile word advert_channel; /* f5f2 */
extern volatile word advert_control; /* f6b7 */
word rom____libgatt_lib_db_4015(word channel);
void rom____libgatt_lib_db_3944(word *state);
void rom____libgatt_lib_db_3945(word *state);
word *rom____libgatt_lib_db_3947(word queue);
void rom____libgatt_lib_db_4023(AdvAddress *address, word *bytes);
void rom____libgatt_lib_db_3925(word *dst, word *source, word size);
word prepare_advertisement(word passthrough, word reserved, volatile AdvWindow frame); /* 4204 */
#endif
