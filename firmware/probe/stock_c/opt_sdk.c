#include "sdk.h"

/* These functions mediate between the stock application and the A05 ROM.
 * Substantive link operations stay in the original ROM services. */
void answer_pairing(word handle, word accepted)
{
    typedef void (*Respond)(word, word);
    word id = pending_handle_id;
    if (accepted)
        rom____libgatt_lib_db_471(id, client_fields.field[0], &client_fields);
    else {
        volatile Respond notify = 0;
        notify = (Respond)((word)notify + 0x8851u);
        notify(id, 0xb05);
    }
}

void post_client_request(word handle, ClientFields *fields)
{
    ShortEvent *message;
    ClientFields *stored = (ClientFields *)0x658c;
    *stored = *fields;
    stored->field[0] |= 128;
    pending_handle_id = handle;
    message = rom____libgatt_lib_db_3960(0xacb, 3);
    message->a = fields->field[0];
    message->b = (word)fields;
    rom____libgatt_lib_db_3964(message);
}

void init_link_state(void)
{
    channel_callback = recall_client;
    status_callback = request_client_data;
    notice_callback = post_client_notice;
    request_callback = post_client_request;
    reply_callback = notify_client_data;
}

void set_client_features(word channel, word status, word notice, word request, word reply)
{
    init_link_state();
    if (!channel) channel_callback = 0;
    if (!status) status_callback = 0;
    if (!notice) notice_callback = 0;
    if (!request) request_callback = 0;
    if (!reply) reply_callback = 0;
}

void set_distribution(word enabled)
{
    if (enabled)
        connection_config |= 0x100;
    else
        connection_config &= 0xfeff;
}

void answer_client(word handle, word result)
{
    word channel = rom____libgatt_lib_db_363(handle);
    if (result == 1)
        rom____libgatt_lib_db_4098(client_channels[channel].channel);
    else
        rom____libgatt_lib_db_468(channel);
}

void post_client_notice(word handle, word value)
{
    ShortEvent *message = rom____libgatt_lib_db_3960(0xaca, 3);
    message->a = handle;
    message->b = value;
    rom____libgatt_lib_db_3964(message);
}

void count_attempts(word a, word b, volatile RetryWindow frame)
{
    volatile word *resume = (word *)__builtin_frame_address(0) + 2;
    if (frame.status) {
        if (!retry_wait) {
            if (attempts > 2)
                attempts = 1;
            else
                attempts++;
            if (attempts > 2) {
                retry_wait = 1;
                if (!client_service(StartTimer, 0xe0e1u)(3000000UL, 1,
                        (void (*)(word))(client_offset + 0x8769u)))
                    retry_wait = 0;
            }
        }
    } else {
        attempts = 0;
    }
    *resume = 0x8850;
}

void expire_client(word id)
{
    typedef ClientRecord *(*Lookup)(word);
    typedef void (*Expire)(ClientRecord *, word);
    typedef void (*Reset)(ClientRecord *);
    ClientRecord *record = client_service(Lookup, 0x8501u)(id);
    if (record) {
        record->timer = 0;
        client_service(Reset, 0x8806u)(record);
        client_service(Expire, 0x8811u)(record, 0xb80);
    }
}

void clear_channel(word a, word b, volatile ModeFrame frame)
{
    if (client_mode != 2) {
        ClientRecord *record = frame.record;
        record->channel = 0;
        record->mask = 0;
    }
}

void update_selection(word a, word b, volatile SelectionFrame frame)
{
    ClientRecord *record = frame.record;
    if (client_service(SelectChannel, 0x9685u)(record->channel) == 2)
        request_pending = 1;
}

void complete_notice(word a, word b, volatile NoticeFrame frame)
{
    request_pending = 0;
    if (frame.resume == 0x8bdc && frame.event == 6) {
        word channel = frame.record->channel;
        ShortEvent *message = client_service(Allocate, 0xb6e8u)(0xad0, 2);
        message->a = channel;
        client_service(SendEvent, 0xb620u)(message);
    }
}

word restore_client(word *address)
{
    if (request_pending)
        return 1;
    return rom_SMRequestSecurityLevel_A05(address);
}

void finish_link_event(word type, word *payload)
{
    typedef void (*Finish)(word, word *);
    if (!type || type == 4)
        request_pending = 0;
    ((Finish)(event_offset + 0x849cu))(type, payload);
}
