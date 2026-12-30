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

void on_game_lights(Access *event)
{
    word command = 0;
    switch (event->handle) {
    case 42:
        command = 0x80;
        break;
    case 44:
        command = 0x81;
        break;
    case 46:
        command = 0x87;
        break;
    default:
        command = 0;
    }
    if (command)
        submit_frame(event->payload, &event->length, command);
}

/* Pin changes go to the game, the startup sequence or the board controls
 * according to the current state. A press code of 3 is ignored in play. */
void AppProcessSystemEvent(word event, PinEvent *pins)
{
    word press;
    event_pending = 0;
    press = 0;
    if (event == 2) {
        switch (game_state) {
        case 1:
        case 2:
        case 5:
        case 6:
        case 7:
        case 8:
            press = classify_press(pins, 1);
            handle_press(&press);
            break;
        case 3:
        case 4:
            press = classify_press(pins, 0);
            if (press != 3) {
                if (press == 1)
                    game_button = 1;
                else
                    game_button = 0;
                queue_button(&press);
            }
            break;
        case 9:
            press = classify_press(pins, 1);
            if (press == 1)
                startup_press(&power_up);
            schedule_startup();
            break;
        }
    }
}

void handle_press(word *press)
{
    if (voltage_ok() == 1) {
        switch (*press) {
        case 1:
            if (game_state == 5) {
                if (press_count > 7) {
                    rom_TimerDelete(press_timer);
                    reset_button_action();
                    register void (*callback)(word) = finish_button_timeout;
                    press_timer = rom_TimerCreate(3000000UL, 1, callback);
                    reboot_requested = 1;
                } else {
                    press_count++;
                    if ((press_count & 1) == 0)
                        toggle_ends();
                }
            } else {
                change_state(2);
                if (reboot_requested == 1)
                    rom_WarmReset();
            }
            break;
        case 2:
            if (game_state != 8 && game_state != 5) {
                rom_TimerDelete(scan_timeout);
                register void (*callback)(word) = finish_button_timeout;
                press_timer = rom_TimerCreate(5000000UL, 1, callback);
                set_light_mode(0xfffd);
                change_state(5);
                toggle_ends();
            }
            break;
        }
    } else if (!voltage_ok()) {
        button_interrupt(0);
    }
}

void finish_button_timeout(word timer)
{
    if (reboot_requested == 1) {
        rom_WarmReset();
    } else {
        change_state(8);
        select_power(0);
        set_light_mode(0xfffd);
    }
}

void link_timeout(word timer)
{
    if (scan_timeout == timer) {
        end_discovery();
    } else if (close_timer == timer) {
        close_timer = 0;
        change_state(6);
    } else if (scan_timer_id == timer) {
        scan_timer(timer);
    }
}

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

void unsupported_access(Access *event)
{
    rom_GattAccessRsp(event->connection, event->handle, 0x0a43, 0, 0);
}

void close_link(void)
{
    word status = 0;
    if (idle_timer)
        rom_TimerDelete(idle_timer);
    status = load_settings(&stored_settings);
    if (status)
        set_fault(&link_state, 0xe103);
    clear_link();
    if (!inactive) {
        change_state(2);
        inactive = 1;
    } else {
        set_light_mode(14);
        change_state(8);
    }
}

/* The open and interval-change events have different header lengths. */
void link_opened(OpenEvent *event)
{
    link_interval = event->interval;
    link_latency = event->latency;
    link_timeout_units = event->timeout;
    change_state(3);
}

void interval_changed(IntervalEvent *event)
{
    link_interval = event->interval;
    link_latency = event->latency;
    link_timeout_units = event->timeout;
}

void restart_discovery(void)
{
    change_state(2);
}

void record_link_value(LinkEvent *event)
{
    LinkResult *result = &event->result;
    if (result->status == 0)
        link_value = result->value;
}

word acceptable_interval(void)
{
    if (link_interval < 5 || link_interval > 80)
        return 0;
    return 1;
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

void ignore_link_event(void *event)
{
    /* PR03 consumes event 0xac4 without further action. */
}

void postpone_interval(word timer)
{
    if (interval_timer == timer) {
        register void (*callback)(word) = request_interval;
        interval_timer = rom_TimerCreate(1000000UL, 1, callback);
    }
}

void request_interval(word timer)
{
    LinkRequest parameters;
    if (game_state == 3 || game_state == 4) {
        interval_timer = 0;
        parameters.interval_max = 80;
        parameters.interval_min = 5;
        parameters.latency = 10;
        parameters.timeout = 625;
        rom_LsConnectionParamUpdateReq(peer_address, &parameters);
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

void restart_idle_timer(void)
{
    if (game_state == 4) {
        if (idle_timer)
            rom_TimerDelete(idle_timer);
        inactive = 0;
        register void (*callback)(word) = idle_timeout;
        idle_timer = rom_TimerCreate(5000000UL, 1, callback);
        idle_period = 5000000UL;
    }
}

void idle_timeout(word timer)
{
    if (idle_period == 5000000UL) {
        lights_off();
        register void (*callback)(word) = idle_timeout;
        idle_timer = rom_TimerCreate(120000000UL, 1, callback);
        idle_period = 120000000UL;
    } else if (idle_period == 120000000UL) {
        inactive = 1;
        change_state(6);
        idle_period = 255;
    }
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
void set_retry_timer(word *timer, word enabled)
{
    if (enabled == 1) {
        unsigned long duration = 300000UL;
        register void (*callback)(word) = ack_timeout;
        *timer = rom_TimerCreate(duration, 1, callback);
    } else {
        rom_TimerDelete(*timer);
        *timer = 0;
    }
}

void schedule_scan(word delay, word enable)
{
    if (enable == 1) {
        register unsigned long duration = delay;
        register void (*callback)(word) = scan_timer;
        scan_timer_id = rom_TimerCreate(duration, 1, callback);
    } else {
        rom_TimerDelete(scan_timer_id);
        scan_timer_id = 0;
    }
}

void sleep_expired(word timer)
{
    rom_WarmReset();
}

void schedule_restart(void)
{
    sleep_timer = 0;
    register void (*callback)(word) = sleep_expired;
    sleep_timer = rom_TimerCreate(300000000UL, 1, callback);
}

void renew_restart(void)
{
    if (sleep_timer)
        rom_TimerDelete(sleep_timer);
    schedule_restart();
}

void startup_tick(word timer)
{
    timer_dispatch(timer, &power_up);
    schedule_startup();
}

void schedule_startup(void)
{
    if (power_up.reset == 1)
        rom_WarmReset();
    if (power_up.delay) {
        if (power_up.timer)
            rom_TimerDelete(power_up.timer);
        register unsigned long duration = power_up.delay;
        register void (*callback)(word) = startup_tick;
        power_up.timer = rom_TimerCreate(duration, 1, callback);
    }
}

word arm_light_timer(word enabled, unsigned long *interval)
{
    register unsigned long duration;
    register unsigned long previous;
    if (enabled == 1) {
        duration = *interval;
        register void (*callback)(word) = light_callback;
        return rom_TimerCreate(duration, 1, callback);
    } else {
        /* On cancellation the upper word holds the timer ID. */
        previous = *interval;
        word timer = previous >> 16;
        rom_TimerDelete(timer);
        return 1;
    }
}

/* GATT Service Changed. The client configuration and the pending
 * indication occupy consecutive words in nonvolatile storage. */
void load_changed_config(word *offset)
{
    changed_offset = 0;
    if (current_slot) {
        rom_NvmRead(&changed_config, 1, *offset);
        rom_NvmRead(&changed_pending, 1, *offset + 1);
    } else {
        changed_config = 0;
        changed_pending = 0;
        rom_NvmWrite(&changed_config, 1, *offset);
        rom_NvmWrite(&changed_pending, 1, *offset + 1);
    }
    *offset += 2;
}

void indicate_change(void)
{
    if (changed_pending && changed_config == 2) {
        word range[4];
        range[3] = changed_range[3];
        range[2] = changed_range[2];
        range[1] = changed_range[1];
        range[0] = changed_range[0];
        rom_GattCharValueIndication(link_id, 3, 4, range);
        changed_pending = 0;
        rom_NvmWrite(&changed_pending, 1, changed_offset + 1);
    }
}

void mark_change(void)
{
    if (current_slot && changed_config == 2) {
        changed_pending = 1;
        rom_NvmWrite(&changed_pending, 1, changed_offset + 1);
    }
}

word change_enabled(void)
{
    if (current_slot && changed_config == 2)
        return 1;
    return 0;
}

void read_changed_config(Access *event)
{
    word data[2];
    word *out;
    word status = 0x0a02;
    word length = 0;
    if (event->handle == 4) {
        out = data;
        length = 2;
        rom_BufWriteUint16(&out, changed_config);
        status = 0;
    }
    rom_GattAccessRsp(event->connection, event->handle, status, length, data);
}

void write_changed_config(Access *event)
{
    word *data;
    word status = 0x0a03;
    word config;
    data = event->payload;
    if (event->handle == 4) {
        config = rom_BufReadUint16(&data);
        if (config == 2 || config == 0) {
            changed_config = config;
            rom_NvmWrite(&changed_config, 1, changed_offset);
            status = 0;
        } else {
            status = 0x0afd;
        }
    }
    rom_GattAccessRsp(event->connection, event->handle, status, 0, 0);
}

word service_handle(word handle)
{
    if (handle >= 1 && handle <= 4)
        return 1;
    return 0;
}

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

word store_settings(word index, GameSettings *record)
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

word load_settings(SettingList *settings)
{
    word status = 0x103;
    word i;
    if (saved_slot && saved_slot < 6) {
        i = 1;
        do {
            status = read_settings_record(i, &settings->slots[i - 1]);
            if (status)
                break;
            i++;
        } while (i <= saved_slot);
        settings->count = i - 1;
    } else {
        settings->count = 0;
        status = 0;
    }
    return status;
}

word read_name_number(word *value)
{
    return rom_NvmRead(value, 1, 4);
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

word write_setting(word *data, word count, word offset)
{
    return rom_NvmWrite(data, count, offset);
}

/* Fault records contain a marker followed by the code. */
word load_fault(word *fault)
{
    word record[2], result;
    result = rom_NvmRead(record, 2, 75);
    if (record[0] == 0xbeef)
        *fault = record[1];
    else
        *fault = 0;
    return result;
}

word save_fault(word *fault)
{
    word record[2];
    record[0] = 0xbeef;
    record[1] = *fault;
    return rom_NvmWrite(record, 2, 75);
}

void init_fault(LinkState *state)
{
    word fault;
    load_fault(&fault);
    state->fault = fault;
}

void set_fault(LinkState *state, word fault)
{
    state->fault = fault;
    save_fault(&state->fault);
}

word *discovery_flags(void)
{
    return &discovery_ready;
}

/* Discovery, advertising data and the local name. */
word start_discovery(void)
{
    rom_GattConnectReq(0, 20);
    return set_advertising(1, 0, 1);
}

void stop_discovery(void)
{
    cancel_connect();
    set_advertising(0, 0, 1);
}

word set_discovery_mode(void)
{
    advertisement.status = rom_GapSetMode(3, 2, 3, 2, 1);
    advertisement.status |= rom_GapSetAdvInterval(25000UL, 50000UL);
    if (advertisement.status)
        return advertisement.status;
    return set_advertising_data();
}

word set_advertising_data(void)
{
    advertisement.status = store_advertising(0, 0, 0);
    if (advertisement.status)
        return advertisement.status;
    advertisement.status = advertise_name();
    if (advertisement.status)
        return advertisement.status;
    advertisement.status = advertise_tx_power();
    return advertisement.status;
}

void build_local_name(word *name)
{
    word number = 0xffff;
    read_name_number(&number);
    word bytes[2] = { number >> 8, number };
    word suffix[4];
    format_hex(bytes, suffix, 2);
    name[0] = 'D';
    name[1] = 'r';
    name[2] = 'o';
    name[3] = 'p';
    name[4] = 'M';
    name[5] = 'i';
    name[6] = 'x';
    name[7] = ' ';
    name[8] = 'M';
    name[9] = '0';
    name[10] = suffix[0];
    name[11] = suffix[1];
    name[12] = suffix[2];
    name[13] = suffix[3];
}

word advertise_name(void)
{
    build_local_name(&advertisement.data[1]);
    advertisement.data[0] = 9;
    advertisement.data[15] = 0;
    return store_advertising(16, advertisement.data, 0);
}

word advertise_tx_power(void)
{
    word advert[2];
    word power;
    advert[1] = power_template[1];
    advert[0] = power_template[0];
    advert[0] = 10;
    power = 255;
    advertisement.status = power_level(&power);
    if (advertisement.status == 0) {
        advert[1] = power;
        return store_advertising(2, advert, 0);
    }
    return advertisement.status;
}

word read_local_name(Access *event)
{
    build_local_name(advertisement.data);
    if (event->handle == 7) {
        rom_GattAccessRsp(event->connection, event->handle, 0, 18, advertisement.data);
        return 1;
    }
    return 0;
}

void format_hex(word *src, word *dest, word count)
{
    const word *digits = hex_digits;
    word i;
    for (i = 0; i < count; i++) {
        *dest = digits[(*src >> 4) & 15];
        dest++;
        *dest = digits[*src & 15];
        src++;
        dest++;
    }
}

/* The battery report saturates outside the range 600 to 1170. */
word read_battery(Access *event)
{
    word percent;
    if (event->handle == 25) {
        percent = battery_percent();
        rom_GattAccessRsp(event->connection, event->handle, 0, 1, &percent);
        return 1;
    }
    return 0;
}

word battery_percent(void)
{
    register unsigned long percent;
    word sample;
    unsigned long scaled;
    sample = measure_input(0);
    if (sample <= 600)
        return 0;
    if (sample > 1169)
        return 100;
    sample -= 600;
    scaled = (unsigned long)sample * 100;
    percent = scaled / 570UL;
    return (word)percent;
}
