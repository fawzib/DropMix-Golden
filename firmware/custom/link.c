#include "link.h"

/* These are stock PR03 entry points. The word addresses in the headers
 * determine placement. Register locals retain the XAP argument order. */
word *get_database(word *size)
{
    /* Set the last four bytes of the 18-byte Firmware Revision String
     * just before GATT registration. Two ASCII characters per XAP word. */
    attribute_table[72] = DG_FAMILY;
    attribute_table[73] = DG_DIGITS;
    *size = 281;
    return attribute_table;
}

/* Pin changes go to the game, the startup sequence or the board controls
 * according to the current state. A press code of 3 is ignored in play. */

void end_discovery(void)
{
    if ((word)(game_state - 1) < 2) {
        stop_discovery();
        change_state(8);
        set_light_mode(12);
    }
}

/* Attribute routing. The original update service still handles its own
 * range. Normal reads fall through to the name, power and battery values. */
void route_access(Access *event)
{
    word accepted;
    if (event->flags & 2) {
        if (ota_in_range(event->handle)) {
            ota_write(event);
        } else if (service_handle(event->handle)) {
            write_changed_config(event);
        } else {
            accepted = game_write(event, &active_settings);
            if (*pending_settings() == 1)
                store_settings(current_slot, &active_settings);
        }
    } else if (event->flags & 1) {
        if (ota_in_range(event->handle)) {
            ota_read(event);
        } else if (service_handle(event->handle)) {
            read_changed_config(event);
        } else {
            accepted = game_read(event);
            if (!accepted)
                accepted = read_local_name(event);
            if (!accepted)
                accepted = read_power(event);
            if (!accepted)
                accepted = read_battery(event);
            if (!accepted)
                unsupported_access(event);
        }
    }
}

/* The open and interval-change events have different header lengths. */
void link_opened(register OpenEvent *event)
{
    link_interval = event->interval;
    link_latency = event->latency;
    link_timeout_units = event->timeout;
    change_state(3);
}

void restart_discovery(void)
{
    change_state(2);
}

void check_interval(void)
{
    if (!acceptable_interval()) {
        rom_TimerDelete(interval_timer);
        interval_timer = 0;
        register void (*callback)(word) = request_interval;
        interval_timer = rom_TimerCreate(30000000UL, 1, callback);
    }
}

/* The case order, including the unused event range and the two discovery
 * calls for 0xa80, reproduces the original event dispatch. */
word AppProcessLmEvent(word event, void *data)
{
    switch (event) {
    case 0xa80:
        restart_discovery();
        restart_discovery();
        break;
    case 0xa9c:
        route_access(data);
        break;
    case 5:
        link_complete(data);
        break;
    case 0xa82:
        link_connected(data);
        break;
    case 0xa83 ... 0xa99:
        break;
    case 0x3e:
        link_opened(data);
        break;
    case 0x40:
        interval_changed(data);
        break;
    case 0xae9:
        break;
    case 0xaea:
        check_interval();
        break;
    case 0xac3:
        link_event_ac3(data);
        break;
    case 0xacb:
        link_event_acb(data);
        break;
    case 0xac6:
        link_event_ac6(data);
        break;
    case 0xaca:
        link_event_aca(data);
        break;
    case 0xac4:
        ignore_link_event(data);
        break;
    case 0xac0:
        link_event_ac0(data);
        break;
    case 8:
        record_link_value(data);
        break;
    case 0xa9a:
        handle_ack(data);
        break;
    default:
        break;
    }
    restart_idle_timer();
    return 1;
}

void clear_link(void)
{
    link_id = 0xffff;
    link_interval = 0;
    link_timeout_units = 0;
    current_slot = 0;
    link_value = 0;
    close_timer = 0xff;
    interval_timer = 0xff;
    /* PR03 clears this word both before and after subscriptions. */
    active_settings.value = 0;
    link_ready = 1;
    active_settings.subscriptions = 0;
    active_settings.value = 0;
    reboot_requested = 0;
    press_count = 0;
    idle_timer = 0;
}

/* States 1 and 2 advertise, 3 starts the reader and 4 restores the
 * subscriptions. State 6 requests a disconnect. State 7 handles closure. */
void change_state(word next)
{
    word index;
    if (game_state == next)
        return;
    game_state = next;
    switch (game_state) {
    case 1:
    case 2:
        select_power(1);
        set_light_mode(11);
        if (!*discovery_flags())
            prepare_discovery(1, 0);
        if (!start_discovery()) {
            register void (*callback)(word) = link_timeout;
            scan_timeout = rom_TimerCreate(37200000UL, 1, callback);
        }
        break;
    case 3:
        set_light_mode(0xfffd);
        set_light_mode(16);
        start_game_reader();
        break;
    case 4:
        if (!current_slot) {
            index = assign_settings(0, &active_settings);
            if (index && index != 0xffff) {
                if (select_slot(index))
                    set_fault(&link_state, 0xe102);
                else
                    current_slot = index;
            } else {
                change_state(6);
                set_fault(&link_state, 0xe101);
            }
        }
        restore_subscriptions(&active_settings);
        break;
    case 6:
        rom_GattDisconnectReq(link_id);
        break;
    case 7:
        close_link();
        break;
    case 8:
        set_light_mode(0xfffd);
        select_power(0);
        break;
    }
}

void start_game_reader(void)
{
    register word *cid = &link_id;
    open_game(cid, (word)&scan_context);
    if (!reader_start(&scan_context))
        set_fault(&link_state, 0xe109);
}

/* TimerCreate takes microseconds. PR03 uses one-shot timers here. */

void sleep_expired(register word timer)
{
    rom_WarmReset();
}

void schedule_restart(void)
{
    sleep_timer = 0;
    register void (*callback)(word) = sleep_expired;
    sleep_timer = rom_TimerCreate(300000000UL, 1, callback);
}

/* GATT Service Changed. The client configuration and the pending
 * indication occupy consecutive words in nonvolatile storage. */

/* Saved client slots are numbered 1 to 5. See settings.c for the layout. */
word open_settings(void)
{
    word status = nvm_install();
    if (status == 0 || status == 0x100)
        return init_settings();
    return status;
}

void invalidate_cache(void)
{
    reset_cache();
    settings_cache[0] = 0xffff;
    rom_NvmWrite(settings_cache, 1, 2);
}

word store_settings(register word index, register GameSettings *record)
{
    return write_settings_record(index, record);
}

word assign_settings(word index, GameSettings *record)
{
    /* Both zero checks occur in PR03 before selecting a new slot. */
    if (index == 0 || index < 1)
        index = saved_slot + 1;
    if (index < 6)
        return write_settings_record(index, record);
    return 0xffff;
}

word select_slot(word index)
{
    if (index && index < 6) {
        saved_slot = index;
        return save_slot();
    }
    return 0xffff;
}

word save_slot(void)
{
    return write_setting(&saved_slot, 1, 3);
}

word load_slot(void)
{
    return rom_NvmRead(&saved_slot, 1, 3);
}

void reset_cache(void)
{
    rom_memset(settings_cache, 0xffff, 10);
}

word write_setting(register word *data, register word count, register word offset)
{
    return rom_NvmWrite(data, count, offset);
}

/* Fault records contain a marker followed by the code. */

void init_fault(LinkState *state)
{
    word fault;
    load_fault(&fault);
    state->fault = fault;
}

void set_fault(LinkState *state, register word fault)
{
    state->fault = fault;
    save_fault(&state->fault);
}

word *discovery_flags(void)
{
    return &discovery_ready;
}

/* Discovery, advertising data and the local name. */

void stop_discovery(void)
{
    cancel_connect();
    set_advertising(0, 0, 1);
}

word advertise_name(void)
{
    build_local_name(&advertisement.data[1]);
    advertisement.data[0] = 9;
    advertisement.data[15] = 0;
    return store_advertising(16, advertisement.data, 0);
}

/* The battery report saturates outside the range 600 to 1170. */
