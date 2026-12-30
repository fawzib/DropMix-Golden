#include "client.h"

void client_response(word index, word kind, word *fields, PendingRecord *record)
{
    word bytes[8];
    word channel;
    struct {
        word converted;
        word saved_index;
        word saved_kind;
        ClientChannel *volatile slot;
    } state;
    word size;

    state.saved_index = index;
    state.saved_kind = kind;
    state.slot = &((ClientChannel *)0x952e)[index];
    channel = state.slot->channel;
    rom____libgatt_lib_db_3924(bytes, fields, 8);
    state.converted = client_service(Convert, 0x85c8u)(bytes, state.saved_kind);
    if ((dword)(state.converted & 15) < 6u ||
            (size = client_service(Length, 0x8580u)(state.converted)) < client_limit) {
        client_service(CloseChannel, 0xd016u)(channel);
    } else {
        state.slot->rest[20] = state.converted;
        if (record)
            record->size = size;
        if (*(ClientNotice *)(client_offset + 0x9738u)) {
            word origin = client_offset;
            word entry = ((LinkEntry *)0x96d7)[state.saved_index].marker;
            (*(ClientNotice *)(origin + 0x9738u))(entry, state.converted);
        } else
            client_service(CloseChannel, 0x8985u)(state.saved_index);
    }
}

void forward_packet(word a, word b, volatile PacketWindow frame)
{
    volatile word *resume = (volatile word *)((word)&frame - 1);
    ClientRecord *record = frame.record;
    ClientPacket *outbound = frame.packet;
    if (outbound->type == 9) {
        AddressRecord *address = (AddressRecord *)((word *)0x952f + record->channel / 3 * 22);
        if (address->type == 1 && (address->flags & 0xc000) == 0xc000) {
            word bytes[3];
            outbound->mode = 1;
            client_service(Pack, 0xb917u)(address->bytes, bytes);
            rom____libgatt_lib_db_3925(outbound->bytes, bytes, 6);
        }
    }
    client_service(CancelTimer, 0xe019u)(record->timer);
    record->timer = client_service(StartTimer, 0xe0e1u)(30000000UL, 1, expire_client);
    word origin = client_offset;
    word length = packet_length[outbound->type];
    ((Forward)(origin + 0x95f2u))(record->channel, length, outbound);
    *resume = 0x83cf;
}
