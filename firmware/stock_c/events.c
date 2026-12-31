#include "events.h"

/* The board stores a one-based client slot. The original ROM performs
 * address matching. The application only checks the result. */
word find_client(word *address)
{
    word index = 1;
    word slot = 0;
    int result = 0;
    word resolvable;
    if (stored_settings.count) {
        resolvable = is_resolvable_address((PeerAddress *)address);
        for (index = 1; index <= stored_settings.count; index++) {
            if (resolvable == 1) {
                result = rom_SMPrivacyMatchAddress(address,
                    stored_settings.slots[index - 1].opaque, 1, 8);
                if (result >= 0) {
                    slot = index;
                    index += stored_settings.count + 1;
                }
            } else {
                if (!rom____libgatt_lib_db_3902(stored_settings.slots[index - 1].peer, address, 5)) {
                    slot = index;
                    index += stored_settings.count + 1;
                }
            }
        }
    }
    return slot;
}

void link_connected(void *event)
{
    word index;
    /* PR03 reserves this word without assigning it. Its previous contents
     * are a machine input, not an initialized C pointer or a fixed offset. */
    word prior_address_slot __attribute__((unused));
    if (!((ConnectionEvent *)event)->status) {
        rom_TimerDelete(scan_timeout);
        link_id = ((ConnectionEvent *)event)->cid;
        connected_peer = ((ConnectionEvent *)event)->address;
        index = find_client(((ConnectionEvent *)event)->address.address);
        current_slot = index;
        if (index) {
            active_settings = stored_settings.slots[index - 1];
            restore_client(((ConnectionEvent *)event)->address.address);
            set_peer_flag(((ConnectionEvent *)event)->address.address, 1);
        } else {
            set_peer_flag(((ConnectionEvent *)event)->address.address, 0);
        }
        if (current_slot) {
            /* The original call takes the pointer from the physical frame. */
            load_changed_config(((volatile LinkFrame *)__builtin_frame_address(0))->prior_address);
            indicate_change();
        }
        if (!acceptable_interval()) {
            rom_TimerDelete(interval_timer);
            interval_timer = 0;
            register void (*callback)(word) = postpone_interval;
            interval_timer = rom_TimerCreate(5000000UL, 1, callback);
        }
    }
}

void link_event_acb(void *event)
{
    if (stored_settings.count < 5)
        answer_pairing(((ClientEvent *)event)->value, 1);
    else
        answer_pairing(((ClientEvent *)event)->value, 0);
}

void link_event_ac6(void *event)
{
    unsigned long input = 0;
    rom_SMPasskeyInput(((ConnectionEvent *)event)->address.address, &input);
}

void link_event_ac3(void *event)
{
    if (((InfoEvent *)event)->info->flags & 4)
        saved_value = ((InfoEvent *)event)->info->value;
    if (((InfoEvent *)event)->info->flags & 16)
        rom_memcpy(saved_blob, ((InfoEvent *)event)->info->data, 8);
}

void link_event_aca(void *event)
{
    word result = 1;
    if (current_slot) {
        register word expected = saved_value;
        register word observed = ((ClientEvent *)event)->value;
        if (expected == observed)
            result = 0;
    } else {
        result = 1;
    }
    answer_client(((ClientEvent *)event)->cid, result);
}

/* PR03 expresses the offset in words and the size in octets. */
word service_slice(word offset, word size, word *data)
{
    if (size > 20 || offset + ((size + 1) >> 1) > 88)
        return 0xa80;
    rom____libgatt_lib_db_3925(data, (word *)(0x9f84u + offset), size);
    return 0;
}

void ota_read(Access *event)
{
    word app;
    word status = 0;
    word size = 0;
    word *data = 0;
    switch (event->handle) {
    case 0x31:
        app = current_app();
        data = &app;
        size = 1;
        break;
    case 0x35:
        data = service_response;
        size = response_size_bytes;
        break;
    case 0x36:
        data = &response_enabled;
        size = 2;
        break;
    default:
        status = 0xa02;
        break;
    }
    rom_GattAccessRsp(event->connection, event->handle, status, size, data);
}

void ota_write(Access *event)
{
    word status = 0xa03;
    word app, offset, enabled;
    switch (event->handle) {
    case 0x31:
        app = *event->payload;
        remember_fields(800, 800, 0, 600);
        status = select_application(app, !!current_slot, active_settings.peer,
            saved_value, 0, saved_blob, change_enabled());
        if (status)
            status = 0xa41;
        break;
    case 0x33:
        if (event->length == 4) {
            offset = rom_BufReadUint16(&event->payload);
            response_size_bytes = rom_BufReadUint16(&event->payload);
            status = service_slice(offset, response_size_bytes, service_response);
        } else {
            status = 0xa0d;
        }
        break;
    case 0x36:
        enabled = rom_BufReadUint16(&event->payload);
        if (enabled == 1 || !enabled) {
            response_enabled = enabled;
            status = 0;
        } else {
            status = 0xafd;
        }
        break;
    }
    rom_GattAccessRsp(event->connection, event->handle, status, 0, 0);
    if (!status) {
        switch (event->handle) {
        case 0x33:
            if (response_enabled == 1)
                rom_GattCharValueNotification(link_id, 0x35, response_size_bytes, service_response);
            break;
        case 0x31:
            mark_change();
            update_pending = 1;
            rom_GattDisconnectReq(link_id);
            break;
        }
    }
}

word init_settings(void)
{
    word marker;
    /* This single store is at Y+3. The original NVM call spans Y+3
     * and the still untouched return slot Y+4. Use the full ABI view
     * for that call instead of passing a two-word count for a scalar. */
    word name_first[1];
    word status;
    reset_cache();
    status = rom_NvmRead(settings_cache, 1, 2);
    if (settings_cache[0] != 0xabcd) {
        status = rom_NvmErase(0);
        if (!status) {
            marker = 0xabcd;
            status = write_setting(&marker, 1, 2);
            if (!status) {
                name_first[0] = rom_Random16();
                status = write_setting(((SettingsFrame *)__builtin_frame_address(0))->name_words, 2, 4);
                saved_slot = 0;
                status = save_slot();
                return status;
            }
            return status;
        }
        return status;
    }
    return load_slot();
}
