#include "settings.h"

/* The power-up event starts the board and the original ROM services.
 * Timer values are in microseconds. */
void on_init(word reason)
{
    word size;
    word *database;
    word status;
    rom_TimerInit(10, timer_slots);
    change_state(0);
    size = 0;
    database = 0;
    initialize_stack();
    rom_GattInstallServerWrite();
    status = open_settings();
    init_fault(&link_state);
    if (!setup_peripheral())
        set_fault(&link_state, 0xe104);
    setup_outputs();
    select_power(1);
    scan_context.cards = &scan_buffer;
    if (!reader_start(&scan_context))
        set_fault(&link_state, 0xe109);
    if (!reset_lights())
        set_fault(&link_state, 0xe110);
    button_init();
    clear_link();
    status = load_settings(&stored_settings);
    if (status)
        set_fault(&link_state, 0xe103);
    if (voltage_ok() == 1) {
        set_light_mode(0xfffd);
        set_light_mode(10);
        if (!power_up.held) {
            database = get_database(&size);
            rom_GattAddDatabaseReq(size, database);
            rom_SMInit(initial_value[stored_settings.count].value);
            rom_SMSetIOCapabilities(3);
        } else {
            change_state(9);
            power_up.delay = 2500000UL;
            register unsigned long duration = power_up.delay;
            register void (*callback)(word) = startup_tick;
            power_up.timer = rom_TimerCreate(duration, 1, callback);
        }
    } else {
        select_power(0);
        set_light_mode(0xfffd);
        button_interrupt(0);
    }
    inactive = 0;
}

void link_complete(void *event)
{
    if (update_pending) {
        select_power(0);
        reset_system();
    } else {
        link_ready = ((CompleteEvent *)event)->ready;
        change_state(7);
    }
}

word is_resolvable_address(PeerAddress *address)
{
    if (address->type != 1 || (address->high & 0xc000) != 0x4000)
        return 0;
    return 1;
}

word prepare_discovery(word enable, word options)
{
    rom_SMPrivacyRegenerateAddress(0);
    if (enable == 1) {
        if (!discovery_ready) {
            if (set_discovery_mode())
                return 0xf0;
            discovery_ready = 1;
        }
        word mode_id = 20;
        rom_GattConnectReq(0, mode_id);
    }
    return 0;
}

word ota_in_range(word handle)
{
    register word result = 0;
    if (handle > 0x2e)
        result = 1;
    return result;
}

/* Client records use 15 NVM words per slot. Keep opaque fields unchanged.
 * PR03 writes peer, value, eight opaque words, then subscriptions. */
word write_settings_record(word index, GameSettings *record)
{
    word status;
    word offset = index * 15 - 10;
    status = write_setting(record->peer, 5, offset);
    offset += 5;
    if (!status) {
        status = write_setting(&record->value, 1, offset);
        offset++;
        if (!status) {
            status = write_setting(record->opaque, 8, offset);
            offset += 8;
            if (!status) {
                status = write_setting(&record->subscriptions, 1, offset);
                if (!status)
                    return index;
                return 0;
            }
            return 0;
        }
        return 0;
    }
    return 0;
}

word read_settings_record(word index, GameSettings *record)
{
    word offset;
    word status;
    if (index < 6 && index) {
        offset = index * 15 - 10;
        status = rom_NvmRead(record->peer, 5, offset);
        if (!status) {
            offset += 5;
            status = rom_NvmRead(&record->value, 1, offset);
            offset++;
            if (!status) {
                status = rom_NvmRead(record->opaque, 8, offset);
                offset += 8;
                if (!status) {
                    status = rom_NvmRead(&record->subscriptions, 1, offset);
                    return status;
                }
                return status;
            }
            return status;
        }
        return status;
    }
    return 0;
}

void reset_button_action(void)
{
    SettingList settings;
    word index;
    load_settings(&settings);
    index = 0;
    for (index = 0; index < settings.count; index++)
        set_peer_flag(settings.slots[index].peer, 0);
    invalidate_cache();
    change_state(8);
    set_light_mode(14);
    set_light_mode(13);
    reboot_requested = 1;
}

void link_event_ac0(void *event)
{
    if (!((PairResult *)event)->status) {
        if (close_timer) {
            rom_TimerDelete(close_timer);
            close_timer = 0;
        }
        active_peer = ((PairResult *)event)->peer;
        change_state(4);
    } else if (!close_timer) {
        register void (*callback)(word) = link_timeout;
        close_timer = rom_TimerCreate(120000000UL, 1, callback);
    }
}
