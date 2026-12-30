#include "client.h"

void client_request(word a, word b, volatile RequestWindow frame)
{
    ClientRecord *record = frame.record;
    word kind = frame.kind;
    ClientFields *fields = frame.fields;
    if (kind & 128) {
        frame.kind &= 0xff7f;
        fields->field[0] &= 0xff7f;
    } else {
        if ((kind == 1 || kind == 11) && request_pending)
            rom_return_19_busy();
        word mask = record->mask;
        if ((mask & (1u << (kind - 1))) && !(mask & kind_mask[kind]) &&
                !retry_wait && (kind == 1 || kind == 11)) {
            request_pending = 1;
            if (request_callback) {
                request_callback((word)record, fields);
                rom_return_19_reported();
            }
        }
    }
}

void forward_link_event(word *payload)
{
    IncomingEvent *event = (IncomingEvent *)payload;
    ClientRecord *record = client_service(LookupClient, 0x8544u)(event->channel);
    /* XAP GCC saves the lookup result at Y+2 in this five-word frame.
     * The stock test reloads that saved pointer after checking the limit.
     * Recheck the frame before changing locals or optimization here. */
    __sync_synchronize();
    word index;
    if (client_limit) {
        if (*(ClientRecord **)((word *)__builtin_frame_address(0) + 2) &&
                (record->mask & 0x1c0f) == 0x1000) {
            client_service(UseExisting, 0xd049u)(event->channel, (word *)record + 9);
            return;
        }
        index = client_service(SelectChannel, 0x9237u)(event->channel);
        if (index != 0xffff)
            goto dispatch;
    }
    client_service(CloseChannel, 0xd016u)(event->channel);
    return;
dispatch:
    if (reply_callback)
        reply_callback(index, event->kind, event->part);
    else
        client_response(index, event->kind, event->part, (PendingRecord *)record);
}
