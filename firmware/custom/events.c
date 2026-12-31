#include "events.h"

/* The board stores a one-based client slot. The original ROM performs
 * address matching. The application only checks the result. */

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
