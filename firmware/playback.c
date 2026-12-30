/* Small application-side adapter for a replacement identified by its own
 * reader path. No calls to the radio, updater, Bluetooth or scan scheduler. */
#include "board.h"
#include <limits.h>

bool board_decode_record(const Field *tag,const Octet *value,unsigned length,
                         Octet record[GAME_DETAIL_BYTES]) {
    if (!record || !tag || !value || tag->capacity<length) return false;
    if (tag->uid_length!=8 || tag->uid[7]!=0xe0 || !tag->uid[6] || tag->uid[6]>=255) return false;
#if UCHAR_MAX > 255
    if (record[0]>255 || record[1]>255) return false;
    for (unsigned i=0;i<6;++i) if (tag->uid[i]>255) return false;
#endif
    uint16_t id;
    if (tag->kind==NDEF_TYPE5 && length==45) {
        id=golden_read_ndef(value,45);
    } else if (tag->kind==DEDICATED_V && length==COMPACT_BYTES &&
               !(tag->capacity%4) && !golden_slix2(tag->uid)) {
        id=golden_read_compact(value);
    } else return false;
    if (!id || !board_catalog_id(id)) return false;
    /* Preserve both opaque prefix words. The physical serial stays distinct
     * from the selected printed card number, even for equal card choices. */
    record[2]=(Octet)(id>>8);
    record[3]=(Octet)(id&255u);
    for (unsigned i=0;i<6;++i) record[i+4]=tag->uid[5-i];
    return true;
}
