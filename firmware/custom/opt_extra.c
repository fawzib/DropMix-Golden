#include "extra.h"

void initialize_stack(void)
{
    rom____libgatt_lib_db_74();
    rom_l2cap_init();
    rom____libgatt_lib_db_465();
    init_link_state();
    connection_config = 0x607;
    rom____libgatt_lib_db_139();
    rom_memset(stack_area.entries, 0, sizeof(stack_area.entries));
    stack_area.entries[0].marker = 0xffff;
    stack_area.entries[1].marker = stack_area.entries[0].marker;
    register_link_callbacks();
}

void set_storage_power(word active)
{
    if (storage_supply.enabled) {
        if (active == 0)
            rom_PioSet(storage_supply.pin, storage_supply.standby);
        else
            rom_PioSet(storage_supply.pin, !storage_supply.standby);
    }
}

void setup_storage(word enable, word level, word pin)
{
    void (*const i2c_enable)(word) = (void (*)(word))&i2c_enable_entry;
    void (*const init_bus)(word, word, word, word) =
        (void (*)(word, word, word, word))&i2c_init_entry;
    void (*const set_clock)(word, word) = (void (*)(word, word))&i2c_clock_entry;
    void (*const set_mode)(word, word) = (void (*)(word, word))&pin_mode_entry;
    void (*const set_direction)(word, word) = (void (*)(word, word))&pin_direction_entry;

    i2c_enable(0);
    init_bus(255, 255, 2, 7);
    set_clock(15, 21);
    i2c_enable(1);
    storage_supply.enabled = enable;
    if (enable) {
        storage_supply.pin = pin & 31;
        storage_supply.standby = level;
        set_mode(storage_supply.pin, 0);
        set_direction(storage_supply.pin, 1);
        set_storage_power(0);
    }
}

void exchange_values(word a, word b, word c, word d)
{
    Callback begin = (Callback)&transfer_enter_entry;
    begin();
    transfer_data[0] = a;
    transfer_data[1] = b;
    transfer_data[2] = c;
    transfer_data[3] = d;
    transfer_active = 1;
    /* PR03 samples the completion flag twice on each iteration. */
    while (!(transfer_done | transfer_done)) { }
    transfer_active = 0;
    rom____libgatt_lib_db_4283();
}

#include "bus.h"

/* Physical signals are named by the observed mailbox path. */
void light_bus(word enabled)
{
    if (enabled == 1)
        rom_PioSetModes(0x901a0UL, 16);
    else {
        rom_PioSetModes(0x901a0UL, 0);
        rom_PioSetDirs(0x901a0UL, 0x900a0UL);
        rom_PioSet(5, 0);
        rom_PioSet(7, 0);
        rom_PioSet(19, 0);
        rom_PioSet(16, 0);
    }
}

word setup_peripheral(void)
{
    peripheral_disable();
    rom_PioSetPullModes(1UL << 8, 3);
    rom_PioSetPullModes(1UL << 19, 3);
    rom_PioSetPullModes(1UL << 16, 3);
    light_bus(1);
    set_peripheral_mode(1);
    load_peripheral(0x1d9);
    *(volatile word *)0xe820 = 0;
    *(volatile word *)0xe824 = 2;
    peripheral_enable();
    return 1;
}

word peripheral_finish(register word limit)
{
    if (last_command == 0xd7) {
        /* Bound a stalled panel transfer, retaining the factory game wait. */
        while (!*completion && ++limit) {}
    } else {
        while (!*completion && limit) wait_cycle();
    }
    *(volatile word *)0xe823 = 0;
    bus_busy = 0;
    return !!limit;
}

word send(word *data, word length, word sync)
{
    peripheral_disable();
    peripheral_enable();
    if (!bus_busy) {
        peripheral_pack(data, length);
        if (sync == 1) {
            transfer_limit = 87;
            tx_box[11] = 0;
        } else {
            transfer_limit = 900;
            tx_box[11] = 0x1111;
        }
        request_transfer();
        return peripheral_finish(transfer_limit);
    }
    return 0;
}

word receive(word *address, word *data, word length, word sync)
{
    if (!bus_busy) {
        read_request[0] = *address;
        read_request[1] = 255;
        if (!send(read_request, length, sync)) return 0;
        peripheral_unpack(data, length);
        return 1;
    }
    return 0;
}

void unpack_record(word *data, word length)
{
    byte_index = 0;
    rx_index = 0;
    for (byte_index = 0; byte_index < length + 1; byte_index++) {
        high_byte = rx_box[rx_index];
        high_byte >>= 8;
        high_byte &= 255;
        low_byte = rx_box[rx_index];
        low_byte &= 255;
        rx_index++;
        /* The first low byte is the command response. */
        if (!byte_index)
            data[byte_index] = high_byte;
        else {
            data[byte_index] = low_byte;
            byte_index++;
            data[byte_index] = high_byte;
        }
    }
}

void peripheral_unpack(word *data, word length)
{
    byte_index = 0;
    for (byte_index = 0; byte_index < length; byte_index++) {
        data[byte_index] = rx_box[byte_index];
        data[byte_index] >>= 8;
        data[byte_index] &= 255;
    }
}

word request_transfer(void)
{
    if (!bus_busy) {
        bus_busy = 1;
        peripheral_start();
        return 1;
    }
    return 0;
}

void peripheral_pack(word *data, word length)
{
    /* Preserve each access to the peripheral window. */
    volatile word *out = tx_box;
    for (byte_index = 0; byte_index < length / 2; byte_index++) {
        *out = data[1];
        *out <<= 8;
        *out |= data[0];
        data += 2;
        out++;
    }
    *(volatile word *)0xe820 = length & 255;
}

word reply_handle(void)
{
    word handle;
    tx_box[11] = 0xaaaa;
    request_transfer();
    peripheral_finish(4464);
    handle = rx_box[4];
    handle = (handle >> 8) | (handle << 8);
    return handle;
}

#include "display.h"

enum {
    FRAME_COMMAND = 0x80, FRAME_SIZE = 20, ALL = 255,
    WALK = 10, ROTATE = 11, PATTERN = 12, BLINK = 13, IDLE = 0xffff
};

void submit_lights(word *frame, word length)
{
    send(frame, length, 2);
}

void send_light_reset(void)
{
    rom_memset(light_frame, 0, FRAME_SIZE);
    light_frame[0] = 0x8c;
    light_frame[1] = 0;
    submit_lights(light_frame, 2);
}

word light_number(word *index)
{
    if (*index < 10)
        return light_order[*index];
    return 0;
}

void status_update(word light, word color)
{
    light_frame[0] = FRAME_COMMAND;
    light_frame[1] = FRAME_SIZE;
    rom_memset(&light_frame[2], 0, FRAME_SIZE);
    if (light != ALL && light) {
        light_frame[2 * light] = (color >> 8) & 15;
        light_frame[2 * light + 1] = color;
    } else {
        for (light_index = 0; light_index < FRAME_SIZE; light_index++) {
            light_frame[light_index + 2] = (color >> 8) & 15;
            light_index++;
            light_frame[light_index + 2] = color;
        }
    }
    submit_lights(light_frame, 22);
}

void clear_frame(void)
{
    for (light_index = 0; light_index < 22; light_index++)
        light_frame[light_index] = 0;
}

void button_init(void)
{
    pin_mode(BUTTON_PIN, 0);
    rom_PioSetDir(BUTTON_PIN, 0);
    button_interrupt(1);
    button_state[0] = 0;
    button_state[1] = 0;
    last_press[0] = 0;
    last_press[1] = 0;
    last_press[2] = 0;
}

void button_interrupt(word enabled)
{
    if (enabled == 1)
        rom_PioSetEventMask(1UL << BUTTON_PIN, 3);
    else
        rom_PioSetEventMask(1UL << BUTTON_PIN, 0);
}

void drive_lights(word level)
{
    rom_PioSet(LIGHT_ENABLE, level);
    light_bus(0);
}

void switch_lights(word powered)
{
    if (!powered)
        set_light_mode(14);
    else {
        set_light_mode(15);
        drive_lights(1);
        light_bus(1);
    }
}

void select_power(word powered)
{
    switch_reader(powered);
    switch_lights(powered);
    if (powered == 1)
        rom_SleepModeChange(0);
    else
        rom_SleepModeChange(1);
}

void light_tick(word timer)
{
    if (light_timer == timer) {
        switch (mode) {
        case ROTATE: rotate_step(); break;
        case WALK: status_step(); break;
        case PATTERN: pattern_step(); break;
        case BLINK: blink_step(); break;
        }
        run_pending_mode();
    }
}

void indicator(void)
{
    period = 0;
    status_update(ALL, 0xfff);
    mode = IDLE;
}

void run_pending_mode(void)
{
    word i;
    if (mode == IDLE) {
        if (pending_count) {
            set_light_mode(pending_mode[0]);
            /* PR03 repeatedly replaces the head. Keep the fixed destination. */
            for (i = 0; i < 2; i++)
                pending_mode[0] = pending_mode[i + 1];
            pending_count--;
        } else
            set_light_mode(0xfffd);
    }
}

void blink_step(void)
{
    if (!(position & 1))
        status_update(ALL, 0x0f0);
    else
        lights_off();
    position++;
    if (position < 10) {
        mode = BLINK;
        period = 200000UL;
        light_timer = arm_light_timer(1, &period);
    } else
        mode = IDLE;
}

void pattern_step(void)
{
    if (position == 9) {
        position = 0;
        passes++;
    } else
        position++;
    status_update(light_number(&position), 0xf00);
    if (passes < 2) {
        mode = PATTERN;
        period = 100000UL;
        light_timer = arm_light_timer(1, &period);
    } else {
        mode = IDLE;
        lights_off();
    }
}

void light_pattern(void)
{
    passes = 0;
    position = 0;
    mode = PATTERN;
    period = 100000UL;
    status_update(position + 1, 0xf00);
    light_timer = arm_light_timer(1, &period);
}

void status_step(void)
{
    word *frame;
    word length;
    prepare_frame(&frame);
    rom_memset(frame, 0, FRAME_SIZE);
    frame[2 * (4 - position)] = 15;
    frame[2 * (4 - position) + 1] = 0xfff;
    frame[2 * (9 - position)] = 15;
    frame[2 * (4 - position) + 11] = 0xfff;
    length = FRAME_SIZE;
    submit_frame(frame, &length, FRAME_COMMAND);
    if (position) {
        position--;
        period = 200000UL;
        light_timer = arm_light_timer(1, &period);
    } else {
        period = 0;
        mode = IDLE;
    }
}

void rotate_step(void)
{
    if (position == 9)
        position = 0;
    else
        position++;
    status_update(light_number(&position), 0xfff);
    period = 200000UL;
    light_timer = arm_light_timer(1, &period);
}

void toggle_ends(void)
{
    if (!alternate_end) {
        status_update(light_number(&alternate_end), 0x00f);
        alternate_end = 9;
    } else {
        status_update(light_number(&alternate_end), 0x00f);
        alternate_end = 0;
    }
}

void enable_pwm(word enabled)
{
    if (enabled == 1) {
        pin_mode(29, 4);
        configure_pwm(0, 0, 167, 167, 500, 167, 167, 500, 0);
        rom_PioEnablePWM(0, 1);
    } else
        rom_PioEnablePWM(0, 0);
}

void flash_all(word timer)
{
    flash_color(0xfff);
    lights_off();
}

void flash_then_sleep(word timer)
{
    flash_color(0xf00);
    select_power(0);
    set_light_mode(0xfffd);
}

void flash_color(unsigned long color)
{
    lights_off();
    status_update(ALL, (word)color);
    rom_TimeDelayUSec(65000);
    lights_off();
}

void display_report(word command)
{
    report_length = 0;
    submit_frame(&game_report, &report_length, command);
}

void set_light_mode(word next)
{
    if (mode != next) {
        if ((mode == WALK || mode == PATTERN || mode == BLINK) &&
            next != 0xfffd && next != 0xfffe && next != IDLE &&
            next != 14 && next != 15) {
            if (pending_count < 3) {
                pending_mode[pending_count] = next;
                pending_count++;
            }
        } else {
            switch (next) {
            case 9: status_update(ALL, 0xfff); break;
            case ROTATE: begin_rotation(); break;
            case WALK: status_walk(); break;
            case PATTERN: light_pattern(); break;
            case BLINK: begin_blink(); break;
            case 0xfffd:
            case IDLE:
                lights_off();
                alternate_end = 0;
                pending_count = 0;
                mode = 0xfffe;
                arm_light_timer(0, (unsigned long *)&light_timer);
                light_timer = 0;
                if (cut_light_power == 1) {
                    send_light_reset();
                    drive_lights(0);
                }
                break;
            case 16:
                indicator();
                break;
            case 14:
            case 15:
                cut_light_power = next == 14;
                break;
            }
        }
    }
}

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

/* Only a Board NFC request can use the center slot for NFC-V. The private
 * mask is wider than the single byte accepted from normal game commands. */
enum { SAVED = 51, TUNE = 65, UID = 79, BLOCK = 87, CARD = 91,
       PREVIEW = 95, REQUEST = 107, RESPONSE = 115, TARGET = CARD+2, TYPE = RESPONSE+8,
       OLD_COUNT, OLD_MASK, OLD_CMD, TID, EPC = TID+12, ORIGINAL = EPC+12, IMAGE = ORIGINAL+12 };
enum { PROBE = 1, ARM, COMMIT, CANCEL };
enum { BUSY = 1, REVIEW, ARMED, PRESSED, WRITTEN, NO_TAG, BAD_READ,
       CHANGED, UNVERIFIED, RESTORE_ERROR, LOCKED = 12, UNSUPPORTED, MULTIPLE, READBACK };
/* Board NFC only opens with at most five native records. Keep the first
 * 50 words untouched, including during preview and radio restoration. */
#define CENTER scan_buffer.slots[2]
#define PANEL 0x104
#define SESSION (scan_context.options[0] == 0xd702)
#define status_code CENTER[RESPONSE+1]
#define family CENTER[TYPE]
#define panel_busy (scan_context.mask == PANEL)
/* Only live while native inventory is idle. */
#define want_v CENTER[50]

#include "game.h"

void open_game(word *cid, word flags)
{
    scan_context.options[0] = 0;
    connection = *cid;
    result_code = 0;
    status_enabled = 0;
    report_enabled = 0;
    button_enabled = 0;
    packet_size = 0;
    opcode = 0;
    pending_handle = 0;
    retry_timer = 0;
    acknowledged = 1;
    retries = 0;
    notify_value = 0;
    queued = 0;
}

void restore_subscriptions(GameSettings *settings)
{
    if (settings->subscriptions & 1)
        report_enabled = 1;
    else
        report_enabled = 0;
    if (settings->subscriptions & 2)
        status_enabled = 1;
    else
        status_enabled = 0;
    if (settings->subscriptions & 4)
        button_enabled = 1;
    else
        button_enabled = 0;
}

void game_notify(word *command)
{
    if (game_state == 4) {
        switch (*command) {
        case 0xa3: report_counts(&scan_context); break;
        case 0xa4: report_records(&scan_context); break;
        case 0xa5: report_prints(&scan_context); break;
        case 0xa6: report_detail(&scan_context); break;
        }
    }
}

void get_button(Access *event)
{
    reply_byte = button_down();
    rom_GattAccessRsp(event->connection, 0x27, 0, 1, &reply_byte);
}

void get_command(Access *event)
{
    word *response = &opcode;
    word size = 1;
    if (SESSION) {
        response = CENTER+RESPONSE;
        size = 9;
    }
    rom_GattAccessRsp(event->connection, 0x1f, 0, size, response);
}

/* PR03 uses the same flag and response handle for these two queries. */
word get_report_cccd(Access *event)
{
    cccd[0] = 0;
    cccd[1] = 0;
    if (report_enabled == 1)
        cccd[0] = 2;
    else
        cccd[0] = 0;
    rom_GattAccessRsp(event->connection, 0x22, 0, 2, cccd);
    return 1;
}

word get_status_cccd(Access *event)
{
    cccd[0] = 0;
    cccd[1] = 0;
    if (report_enabled == 1)
        cccd[0] = 2;
    else
        cccd[0] = 0;
    rom_GattAccessRsp(event->connection, 0x22, 0, 2, cccd);
    return 1;
}

word get_button_cccd(Access *event)
{
    cccd[0] = 0;
    cccd[1] = 0;
    if (button_enabled == 1)
        cccd[0] = 2;
    else
        cccd[0] = 0;
    rom_GattAccessRsp(event->connection, 0x28, 0, 2, cccd);
    return 1;
}

void set_result(word *code, Reader *reader, word empty)
{
    word i;
    result_code = *code;
    status_bytes[0] = result_code >> 8;
    status_bytes[1] = result_code & 255;
    if (empty == 1) {
        for (i = 2; i < 12; i++)
            status_bytes[i] = 0;
    } else {
        for (i = 0; i < 5; i++) {
            status_bytes[2 + 2*i] = reader->cards->status[i] >> 8;
            status_bytes[3 + 2*i] = reader->cards->status[i] & 255;
        }
    }
}

void send_status(word notify)
{
    if (notify == 1) {
        if (status_enabled == 1)
            indicate(0x24, 12, status_bytes);
    } else
        rom_GattAccessRsp(connection, 0x24, 0, 12, status_bytes);
}

word send_report(word notify)
{
    if (notify == 1) {
        if (report_enabled == 1) {
            indicate(0x21, packet_size, packet);
            return 1;
        }
        return 0;
    }
    rom_GattAccessRsp(connection, 0x21, 0, packet_size, packet);
    return 1;
}

void shift_queue(void)
{
    word i = 0;
    for (i = 0; i < 3; i++)
        button_queue[i] = button_queue[i+1];
}

void indicate(word handle, word length, word *value)
{
    pending_handle = handle;
    retry_timer = 0;
    acknowledged = 0;
    retries = 0;
    pending_size = length;
    pending_data = value;
    repeat_indication();
    set_retry_timer(&retry_timer, 1);
}

void repeat_indication(void)
{
    if (retry_timer)
        set_retry_timer(&retry_timer, 0);
    rom_GattCharValueIndication(connection, pending_handle, pending_size, pending_data);
}

void acknowledge(word handle, word success)
{
    if (success == 1) {
        if (pending_handle == handle) {
            acknowledged = 1;
            set_retry_timer(&retry_timer, 0);
        }
        if (queued)
            send_button();
    } else if (!acknowledged && retries != 3) {
        retries++;
        repeat_indication();
        set_retry_timer(&retry_timer, 1);
    }
}

void report_command(Access *event)
{
    word error;
    word command = rom_BufReadUint16(&event->payload);
    switch (command) {
    case 0x60:
        packet_size = next_packet();
        if (packet_size)
            send_report(1);
        else {
            error = 0x802;
            set_result(&error, 0, 1);
        }
        break;
    case 0x61: prepare_report(); break;
    case 0x62: send_report(1); break;
    }
}

#include "bus.h"

#define SCAN_ONE(n) \
    case n: \
        cards->count[n] = 0; \
        cards->status[n] = scan_slot(&mask, &cards->count[n], cards->slots[n], options, detailed); \
        break

#include "link.h"

/* Preserve PR03's drive and antenna trims. Only 2Ch..39h change.
 * These are the high-rate, single subcarrier ISO 15693 receive settings. */
void custom_tune(word *p);
void custom_tune(register word *p)
{
    p[TUNE] = p[TUNE+1] = 0x7b;
    p[TUNE+2] = 8;
    p[TUNE+3] = p[TUNE+4] = p[TUNE+8] = 0;
    p[TUNE+5] = 0x88;
    p[TUNE+6] = 0xa9;
}

void custom_receive(word *p);
void custom_receive(register word *p)
{
    p[TUNE+7] = 15;
    p[TUNE+9] = 2;
    p[TUNE+10] = 0x9c;
    p[TUNE+11] = 0x74;
    p[TUNE+12] = 0x12;
    p[TUNE+13] = 7;
}

/* The FIFO is never sourced from a raw Bluetooth packet. The only write
 * is addressed to the UID that answered the most recent inventory. */
void custom_copy(word *out, word *in, word n);
void custom_copy(register word *out, register word *in, word n)
{
    while (n--) *out++ = *in++;
}

/* Read a whole reply or reject it. Polling is bounded even when a sticker
 * leaves the field. The same command path loads the two radio presets. */
word custom_valid(register word *r);
word custom_valid(register word *r)
{
    if ((r[0] & 18) != 16 || r[2] != want_v)
        return 0;
    if (!want_v) return !(r[1] & 0xe8);
    if (want_v == 5) r[3] ^= 1;
    return !(((r[0] & 12) ^ 12) | r[1] | (r[3] & 0x77));
}


word custom_wait(void);
word custom_wait(void)
{
    for (tx[5] = 512; --tx[5]; ) {
        if (!read_reg(6, tx)) return 0;
        if (tx[0] & 18) return 1;
    }
    return 0;
}

word custom_reply(void);
word custom_reply(void)
{
    if (!read_reg(10, tx+1) || !read_reg(4, tx+2)) return 0;
    return read_reg(12, tx+3);
}

word custom_rx(void);
word custom_rx(void)
{
    for (tx[5] = 0; tx[5] < want_v; tx[5]++)
        if (!read_reg(5, fifo+tx[5])) return 0;
    return 1;
}

word custom_flush(void);
word custom_flush(void)
{
    reg = 0;
    if (!write_reg(0, &reg)) return 0;
    reg = 0x10;
    return write_reg(2, &reg);
}

word custom_idle(void);
word custom_idle(void)
{
    if (!custom_flush()) return 0;
    reg = 127;
    if (!write_reg(6, &reg)) return 0;
    return write_reg(7, &reg);
}

word custom_fifo(void);
word custom_fifo(void)
{
    for (tx[5] = 0; tx[5] < tx[4]; tx[5]++)
        if (!write_reg(5, fifo+tx[5])) return 0;
    return 1;
}

word custom_send(word size, word expected);
word custom_send(word size, word expected)
{
    want_v = expected;
    tx[4] = size;
    if (!custom_idle() || !custom_fifo()) return 0;
    reg = want_v ? 7 : 13;
    return write_reg(0, &reg) && custom_wait() && custom_reply() && custom_valid(tx) && custom_rx();
}

word custom_mode(word *settings, word protocol);
word custom_mode(word *settings, word protocol)
{
    register word i;
    fifo[0] = fifo[1] = protocol;
    if (!custom_send(2, 0)) return 0;
    for (i = 0x2c; i < 0x3a; i++) {
        if (!write_reg(i, settings) || !read_reg(i, &reg) ||
            reg != *settings++) return 0;
    }
    return 1;
}

word custom_inventory(void);
word custom_inventory(void)
{
    fifo[0] = 0x26;
    fifo[1] = 1;
    fifo[2] = 0;
    if (!custom_send(3, 10) || fifo[0] || fifo[9] != 0xe0)
        return 0;
    custom_copy(CENTER+UID, fifo+2, 8);
    return 1;
}

/* ISO 15693 addressed high-rate Read Single Block with Option (lock status).
 * The user's first four bytes and all blocks past block 1 are untouched. */
void custom_address(void);
void custom_address(void)
{
    custom_copy(fifo+2, CENTER+UID, 8);
    fifo[10] = 1;
    fifo[0] = 0x62;
    fifo[1] = 0x20;
}

word custom_read(void);
word custom_read(void)
{
    custom_address();
    if (!custom_send(11, 6) || fifo[0]) return BAD_READ;
    for (inventory.index = 0; inventory.index < 4; inventory.index++)
        CENTER[BLOCK+inventory.index] = fifo[2+inventory.index];
    return fifo[1] ? LOCKED : 0;
}

word custom_equal(word *a, word *b, word size);
word custom_equal(word *a, word *b, word size)
{
    while (size--)
        if (*a++ != *b++) return 0;
    return 1;
}

/* Compare the full UID and old block before sending a single addressed
 * write. A lost acknowledgment or failed verification must never retry. */
word custom_write(void);
word custom_write(void)
{
    if (!custom_equal(CENTER+UID, CENTER+PREVIEW, 12)) return CHANGED;
    custom_address();
    CENTER[CARD] = 'D';
    CENTER[CARD+1] = 'G';
    custom_copy(fifo+11, CENTER+CARD, 4);
    fifo[0] = 0x22;
    fifo[1] = 0x21;
    if (!custom_send(15, 1) || fifo[0] || custom_read() ||
        !custom_equal(CENTER+BLOCK, CENTER+CARD, 4))
        return UNVERIFIED;
    return WRITTEN;
}

word custom_preview(word *p);
word custom_preview(word *p)
{
    custom_copy(p+PREVIEW, p+UID, 12);
    if (p[BLOCK] == 'D' && p[BLOCK+1] == 'G') {
        p[RESPONSE+2] = p[BLOCK+2];
        p[RESPONSE+3] = p[BLOCK+3];
    }
    return REVIEW;
}

word custom_card(void);
word custom_card(void)
{
    word result;
    if (!custom_inventory()) return NO_TAG;
    if (CENTER[REQUEST+2] != PROBE && family != 1) return CHANGED;
    family = 1;
    result = custom_read();
    if (result) return result;
    if (CENTER[REQUEST+2] != PROBE) return custom_write();
    return custom_preview(CENTER);
}

word custom_save(void);
word custom_save(void)
{
    word i;
    for (i = 0; i < 14; i++)
        if (!read_reg(0x2c+i, CENTER+SAVED+i)) return 0;
    custom_tune(CENTER);
    custom_receive(CENTER);
    return 1;
}

void custom_scan(void);
void custom_scan(void)
{
    status_code = BAD_READ;
    if (!custom_save()) return;
    if (custom_mode(CENTER+TUNE, 0))
        status_code = custom_card();
    if (!custom_mode(CENTER+SAVED, 7))
        status_code = RESTORE_ERROR;
    if (!custom_idle())
        status_code = RESTORE_ERROR;
}

/* GAME command D8 is available only with a normal, ready connection.
 * Keep the nine-byte reply in the unused part of the center slot.
 * An A6 request overwrites options, revoking the session. */
void custom_begin(word *b, word *p);
void custom_begin(register word *b, register word *p)
{
    word i;
    p[REQUEST+1] = PANEL;
    p[RESPONSE] = 0xd8;
    p[TYPE] = 0;
    p[RESPONSE+2] = p[RESPONSE+3] = 0;
    p[TARGET] = b[2];
    p[TARGET+1] = b[3];
    for (i = 4; i < 8; i++)
        p[RESPONSE+i] = b[i];
}

word custom_token(word *b);
word custom_token(register word *b)
{
    return b[4] == CENTER[RESPONSE+4] && b[5] == CENTER[RESPONSE+5] &&
           b[6] == CENTER[RESPONSE+6] && b[7] == CENTER[RESPONSE+7] ? b[1] : 0;
}

void custom_snapshot(word *p);
void custom_snapshot(register word *p)
{
    p[REQUEST] = 0xa3;
    p[OLD_COUNT] = scan_buffer.count[2];
    p[OLD_MASK] = scan_context.mask;
    p[OLD_CMD] = scan_context.command;
}

void incoming(Access *event)
{
    register word *b = event->payload;
    opcode = b[0];
    if (opcode != 0xd8) {
        game_parse(b, event->length);
        return;
    }
    if (event->length != 8) return;
    if (b[1] == PROBE) {
        /* Keep the first five native records intact. A zero target is read-only. */
        if (scan_buffer.count[2] > 5 || scan_timer_id) return;
        custom_begin(b, CENTER);
        CENTER[REQUEST+2] = PROBE;
        scan_context.options[0] = 0xd702;

    } else {
        word action;
        if (!SESSION) return;
        action = custom_token(b);
        if (action == CANCEL) {
            scan_context.options[0] = 0;
            return;
        }
        if (action == ARM && status_code == REVIEW) {
            if (!(CENTER[TARGET] | CENTER[TARGET+1])) return;
            status_code = ARMED;
            return;
        }
        if (action != COMMIT || scan_timer_id) return;
        if (status_code != PRESSED && status_code != READBACK) return;
        CENTER[REQUEST+2] = status_code;

    }
    status_code = BUSY;
    custom_snapshot(CENTER);
    last_command = opcode;
    game_parse(CENTER+REQUEST, 8);
}

word custom_press(word press);
word custom_press(word press)
{
    if (press == 1 && status_code == ARMED) {
        status_code = PRESSED;
        return 1;
    }
    return 0;
}

void align_bits(word *data, word size)
{
    word i;
    for (i = 0; i < size; i++)
        data[i] = ((data[i] << 1) | (data[i + 1] >> 7)) & 255;
}

word detail_if_selected(word *data, word *handle, word *id, word *target)
{
    word i;
    /* wait_pin can time out with IRQ set by its final sample. */
    if (request_handle(handle) == 1 || irq == 1) {
        if (target) {
            for (i = 0; i != 6; i++)
                if ((target[i] ^ id[i]) & 255) return 0;
        }
        read_reg(5, &tx[0]);
        read_reg(5, &tx[1]);
        *handle = (tx[1] & 255) | (tx[0] << 8);
        /* A panel request reads the 12-byte TID. Native A6 reads 32 User bytes. */
        if (!target) {
            tx[1] = 0x80;
            tx[2] = 0;
            tx[3] = 0x60;
        } else {
            tx[1] = 0xc0;
            tx[2] = 1;
            tx[3] = 0;
        }
        if (read_detail(handle) == 1 || irq == 1) {
            word n = target ? 32 : 12;
            for (i = 0; i <= n; i++)
                read_reg(5, &data[i]);
            if (!target && ((data[0] & 128) || !read_reg(10, &reg) || reg)) return 0;
            align_bits(data, n);
            return 1;
        }
    }
    return 0;
}

word inventory_round(word slots)
{
    word top_mask, check;
    enable_bit();
    set_receiver(0);
    top_mask = 255;
    fifo[0] = 0x8e;
    fifo[1] = slots == 0 ? 0 : slots <= 32 ? 2 : 3;
    fifo[2] = 0;
    if (slots == 16 || slots == 64) top_mask = 127;
    else if (slots) fifo[2] = 128;
    check = check_bits(fifo, 17);
    check &= 0x3f;
    fifo[2] |= check << 2;
    fifo[2] &= top_mask;
    write_reg(5, &fifo[0]);
    write_reg(5, &fifo[1]);
    write_reg(5, &fifo[2]);
    fifo[0] = 7;
    write_reg(0, &fifo[0]);
    return wait_pin(200);
}

void next_slot(void)
{
    fifo[0] = 0x80;
    write_reg(0x0c, fifo);
    fifo[0] = 1;
    write_reg(0x33, fifo);
    set_receiver(0);
    fifo[0] = 14;
    write_reg(0x2e, fifo);
    fifo[0] = 0;
    write_reg(0, fifo);
    enable_bit();
    fifo[0] = 0;
    write_reg(5, fifo);
    fifo[0] = 7;
    write_reg(0, fifo);
    wait_pin(200);
}

/* Five check bits for the 17-bit inventory command. */
word check_bits(word *bytes, word length)
{
    /* Keep the bit counter in its allocated XAP frame. */
    volatile word used;
    word state = 9;
    word polynomial = 9;
    state <<= 3;
    polynomial <<= 3;
    while (length) {
        if (length < 8) {
            used = length;
            length = 0;
        } else {
            used = 8;
            length -= 8;
        }
        state ^= *bytes++ & (255 << (8 - used));
        do {
            if (state & 128)
                state = (state << 1) ^ polynomial;
            else
                state <<= 1;
        } while (--used);
    }
    state >>= 3;
    return state;
}

word custom_ready(void);
word custom_ready(void)
{
    last_command = 0xd7;
    if (!SESSION || status_code != BUSY || game_state != 4) return 0;
    status_code = MULTIPLE;
    return 1;
}

word custom_restore(word *p);
word custom_restore(register word *p)
{
    scan_context.mask = p[OLD_MASK];
    scan_context.command = p[OLD_CMD];
    last_command = 0;
    return p[OLD_COUNT];
}

/* Mode 3 inventory supplies the PC word and the first ten EPC bytes.
 * Use the six-word TID locally for a swap check. Report only the model. */
word custom_model(word *tid);
word custom_model(register word *tid)
{
    if (tid[0] == 0xe2 && !tid[1] && tid[2] == 0x68 && (tid[3] == 2 || tid[3] == 3))
        return tid[3]+1;
    return 2;
}


word custom_header(word *p);
word custom_header(register word *p)
{
    p[RESPONSE-TID+2] = p[EPC-TID+4];
    p[RESPONSE-TID+3] = p[EPC-TID+5];
    if (p[EPC-TID] != 0x28 && p[EPC-TID] != 0x30)
        return UNSUPPORTED;
    return REVIEW;
}

/* Standard single-word BlockWrite. Address only EPC words 1 through 6.
 * Keep the handle aligned with the four-bit end of the command. */
void custom_payload(word *d, register word *f);
void custom_payload(register word *d, register word *f)
{
    f[3] = 0x10 | (d[0] >> 4);
    f[4] = (d[0] << 4) | (d[1] >> 4);
    f[5] = (d[1] << 4) | (inventory.handle >> 12);
}

void custom_tail(word h);
void custom_tail(register word h)
{
    fifo[6] = h >> 4;
    fifo[7] = h << 4;
}

word custom_ack(word *f);
word custom_ack(register word *f)
{
    if (f[0] >= 128) return 0;
    return ((f[0] << 9) | (f[1] << 1) | (f[2] >> 7)) == inventory.handle;
}

word custom_program(void);
word custom_program(void)
{
    for (inventory.index = 6; inventory.index; --inventory.index) {
        fifo[0] = 0xc7;
        fifo[1] = 0x40;
        fifo[2] = inventory.index << 4;
        custom_payload(CENTER+IMAGE + 2*inventory.index - 2, fifo);
        custom_tail(inventory.handle);
        if (!custom_send(8, 5) || !custom_ack(fifo)) return UNVERIFIED;
    }
    return READBACK;
}

void custom_image(word *p);
void custom_image(register word *p)
{
    p[IMAGE-TID] = 0x28;
    p[IMAGE-TID+1] = p[IMAGE-TID+2] = p[IMAGE-TID+3] = 0;
    p[IMAGE-TID+4] = p[TARGET-TID];
    p[IMAGE-TID+5] = p[TARGET-TID+1];
    custom_copy(p+(IMAGE-TID+6),p+6,6);
}

word custom_native(void);
word custom_native(void)
{
    custom_copy(CENTER+EPC, fifo, 12);
    if (CENTER[REQUEST+2] == PROBE) {
        CENTER[TYPE] = custom_model(CENTER+TID);
        if (family < 3) return UNSUPPORTED;
        custom_copy(CENTER+ORIGINAL, CENTER+TID, 24);
        return custom_header(CENTER+TID);
    }
    if (family == 1 || !custom_equal(CENTER+TID, CENTER+ORIGINAL, 24)) return CHANGED;
    if (CENTER[REQUEST+2] == READBACK) return WRITTEN;
    custom_image(CENTER+TID);
    return custom_program();
}

/* The three high bits of the scan mask choose the number of inventory
 * slots and the retry budget. Preserve the factory retry and exit order. */
word scan_slot(word *mask, word *count, word *data, word *options, word detailed)
{
    register word result = 0;

    if (*mask == PANEL) {
        if (custom_ready()) {
            clear_irq();
            if (inventory_round(0) || irq) goto reply;
            custom_scan();
        }
        goto finish;
    }
    inventory.retries = 0;
    inventory.count = 0;
    inventory.collision = 0;
    inventory.max_retries = 5;
    switch ((*mask >> 5) & 7) {
    case 6: inventory.rounds = 64; break;
    case 5: inventory.rounds = 32; inventory.max_retries = 7; break;
    case 4: inventory.rounds = 16; inventory.max_retries = 10; break;
    default: inventory.rounds = 128;
    }
    clear_irq();
    if (!inventory_round(0) && irq != 1 && !(*read_reg_0d() & 128) && !reader_error_flag())
        inventory.rounds = 0;
    clear_irq();
    if (inventory.rounds) {
        /* A native center stack can reclaim the session's scratch space. */
        if (SESSION && antenna_index == 2)
            scan_context.options[0] = 0;
        inventory_round(inventory.rounds);
        for (inventory.index = 0; inventory.index < inventory.rounds; inventory.index++) {
            if (irq == 1) {
reply:
                clear_irq();
                if (*read_reg_0d() & 128)
                    inventory.collision = 1;
                else if (*read_fifo_length() == 3) {
                    inventory.handle = reply_handle();
                    wait_pin(900);
                    if (irq == 1) {
                        if (*read_fifo_length() > 11) {
                            read_fifo(fifo, 12);
                            if (*mask == PANEL) {
                                if (detail_if_selected(CENTER+TID, &inventory.handle, fifo, 0))
                                    status_code = custom_native();
                            } else if (detailed == 1) {
                                if (detail_if_selected(data, &inventory.handle, fifo + 6, options) == 1) {
                                    inventory.count = 1;
                                    result = 0xa007;
                                }
                            } else if (fifo[0] != 0x28) {
                                result = 0xa002;
                                inventory.count = 0xfe;
                            } else {
                                rom_memcpy(data + inventory.count * 10, fifo + 2, 10);
                                inventory.count++;
                                if (inventory.count == 35)
                                    result = 0xa006;
                            }
                        }
                        clear_irq();
                    }
                }
            }
            if (*mask == PANEL) goto finish;
            if (!result) {
                if (inventory.index == inventory.rounds - 1) {
                    if (inventory.collision == 1) {
                        if (inventory.retries != inventory.max_retries) {
                            inventory.collision = 0;
                            inventory.index = 0;
                            inventory.retries++;
                            inventory_round(inventory.rounds);
                        } else
                            result = 0xa002;
                    }
                } else
                    next_slot();
            } else break;
        }
    } else {
        result = NO_CARDS;
    }
    *count = inventory.count;
    return result;
finish:
    *count = custom_restore(CENTER);
    return scan_buffer.status[2];
}

#include "link.h"

/* These are stock PR03 entry points. The word addresses in the headers
 * determine placement. Register locals retain the XAP argument order. */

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
                if (SESSION && custom_press(press)) return;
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

/* Attribute routing. The original update service still handles its own
 * range. Normal reads fall through to the name, power and battery values. */

void unsupported_access(Access *event)
{
    rom_GattAccessRsp(event->connection, event->handle, 0x0a43, 0, 0);
}

void close_link(void)
{
    word status = 0;
    scan_context.options[0] = 0;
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

void interval_changed(IntervalEvent *event)
{
    link_interval = event->interval;
    link_latency = event->latency;
    link_timeout_units = event->timeout;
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

/* States 1 and 2 advertise, 3 starts the reader and 4 restores the
 * subscriptions. State 6 requests a disconnect. State 7 handles closure. */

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
    /* A queued panel timer belongs to the game if a game command arrives first. */
    if (enable == 1) {
        if (last_command == 0xd8 && scan_timer_id) return;
        register unsigned long duration = delay;
        register void (*callback)(word) = scan_timer;
        scan_timer_id = rom_TimerCreate(duration, 1, callback);
    } else {
        rom_TimerDelete(scan_timer_id);
        scan_timer_id = 0;
    }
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

/* Discovery, advertising data and the local name. */
word start_discovery(void)
{
    rom_GattConnectReq(0, 20);
    return set_advertising(1, 0, 1);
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

#include "game.h"

enum { START = 2, MORE = 3, LAST = 4, INVALID = 5, CONTINUATION = 0x80 };

word begin_report(word *out, word size, word command)
{
    reset_report();
    if (size && command != 0xa0) {
        report.command = command;
        report.current = 0;
        report.result = out;
        report.sent = 0;
        report.total = size;
        report.phase = START;
    } else
        report.phase = INVALID;
    return report.phase;
}

word next_packet(void)
{
    word size = 0;
    word prefix = 0x81;
    switch (report.phase) {
    case START:
    case MORE:
        size = make_packet(&prefix);
        break;
    default:
        size = 0;
    }
    return size;
}

void copy_packet(word *out, word size)
{
    register Report *r = &report;
    while (size--) {
        if (!*r->remaining && !select_segment()) break;
        if (r->command == 0xa5) {
            *out++ = r->current[2];
            r->current += (r->sent & 1) ? 9 : 1;
        } else *out++ = *r->current++;
        --*r->remaining;
        r->sent++;
    }
}

word select_segment(void)
{
    word i;
    for (i = 0; i < 5; i++) {
        if (report.part[i].length) {
            report.current = report.part[i].data;
            report.remaining = &report.part[i].length;
            return 1;
        }
    }
    return 0;
}

word chunk_length(word *first)
{
    word length = 0;
    word total = report.total - report.sent;
    if (*first == 1)
        total++;
    if (total <= 18) {
        length = total;
        report.phase = LAST;
    } else {
        length = 18;
        length |= CONTINUATION;
        report.phase = MORE;
    }
    return length;
}

#include "board.h"

/* The three register queries share the original staging word. A returned
 * pointer is valid only until the next operation using that word. */

void drive_reader(word enabled)
{
    /* Both original paths drive the same level. */
    if (enabled == 1)
        rom_PioSet(READER_ENABLE, 0);
    else
        rom_PioSet(READER_ENABLE, 0);
}

word exchange_reader(word *data, word length, word sync)
{
    if (!bus_busy) {
        send(data, length, sync);
        unpack_record(data, length);
        return 1;
    }
    return 0;
}

void read_fifo(word *buffer, word count)
{
    /* Include the leading register command in the transfer length. */
    rom_memset(buffer, 0x0b, count + 1);
    exchange_reader(buffer, count + 1, 1);
}

/* Keep the three verified card ranges and the five status words intact. */
void clear_counts(Reader *reader)
{
    register word *p = (word *)reader->cards;
    p[0] = p[1] = p[2] = p[3] = p[4] = 0;
    rom_memset(p + 10, 0, 350);
    rom_memset(p + 360, 0, 350);
    rom_memset(p + 710, 0, 3 * 350);
}

void clear_slot_status(Cards *cards)
{
    word i;
    if (panel_busy) return;
    for (i = 0; i < 5; i++)
        cards->status[i] = 0;
}

word status_a4(Reader *reader)
{
    if (any_cards(reader) == 1)
        return OK;
    return NO_CARDS;
}

word status_a5(Reader *reader)
{
    if (any_cards(reader) == 1)
        return OK;
    return NO_CARDS;
}

word any_cards(Reader *reader)
{
    word i;
    for (i = 0; i < 5; i++)
        if (reader->cards->count[i])
            return 1;
    return 0;
}

word detailed_scan(Reader *reader)
{
    scan_slots(reader->mask, reader->cards, reader->options, 1);
    return OK;
}

word ordinary_scan(Reader *reader)
{
    scan_slots(reader->mask, reader->cards, 0, 0);
    return OK;
}

void start_scan(Reader *reader)
{
    scan_slots(reader->mask, reader->cards, 0, 0);
    arm_scan(reader);
}

void arm_scan(Reader *reader)
{
    if (!reader->timer)
        schedule_with_timer(500, 0, reader->timer);
    schedule_with_timer(500, 1, 0);
}

word reader_error_flag(void)
{
    read_reg(0x0a, &reg);
    return !!(reg & 0x10);
}

#include "game.h"

/* Keep the entry called by the fixed report_prints switch. copy_packet
 * now reads the IDs directly so a second request sees the same cards. */
void compact_prints(word *count, word *data)
{
    (void)count;
    (void)data;
}

void combine_prints(word *data, word *result, word count)
{
    register word mix = 0;
    if (count < 128) {
        while (count--) {
            mix ^= (data[2] << 8) | (data[3] & 255);
            data += 10;
        }
    }
    result[0] = mix >> 8;
    result[1] = mix;
}

/* The stock switch arms have constant offsets. Keep each case visible
 * to the compiler so it can reproduce the original five-entry tables. */
#define COUNT_SLOT(n) \
    case n: \
        packet[index] = reader->cards->count[n]; \
        combine_prints((word *)reader->cards + 10 + 350 * (n), \
                       &packet[8 + 2 * (n)], reader->cards->count[n]); \
        break

#define PRINT_SLOT(n) \
    case n: \
        if (reader->cards->count[n] < 128) { \
            card_count = card_count + reader->cards->count[n]; \
            reader->report->part[n].length = reader->cards->count[n] * 2; \
            reader->report->part[n].data = reader->cards->slots[n]; \
            compact_prints(&reader->cards->count[n], (word *)reader->cards + 10 + 350 * (n)); \
        } \
        break

#define RECORD_SLOT(n) \
    case n: \
        if (reader->cards->count[n] < 128) { \
            card_count = card_count + reader->cards->count[n]; \
            reader->report->part[n].length = reader->cards->count[n] * 10; \
            reader->report->part[n].data = reader->cards->slots[n]; \
        } \
        break

#define DETAIL_SLOT(n) \
    case n: \
        if (reader->cards->count[n] && reader->cards->count[n] < 128) { \
            report_size = 32; \
            reader->report->part[n].length = 32; \
            reader->report->part[n].data = reader->cards->slots[n]; \
        } \
        break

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

#include "startup.h"
#include "bus.h"

word voltage_ok(void)
{
    word level = measure_input(0);
    if (level < 810)
        return 0;
    return 1;
}

void early_start(Startup *state)
{
    state->presses = 0;
    state->timer = 0;
    state->step = 0;
    state->reset = 0;
    state->flashes = 0;
    state->delay = 0;
    state->last_event = 0;
    pin_mode(BUTTON_PIN, 0);
    rom_PioSetDir(BUTTON_PIN, 0);
    if (!rom_PioGet(BUTTON_PIN)) {
        state->held = 1;
        state->delay = 2500000UL;
    } else
        state->held = 0;
    schedule_restart();
}

void show_voltage(Startup *state)
{
    lights_off();
    if (!voltage_ok())
        status_update(255, 0xf00);
    else
        status_update(255, 0x0f0);
    state->delay = 1000000UL;
}

void toggle_signal(word enabled)
{
    if (enabled == 1)
        start_signal(20);
    else
        stop_signal();
}

void check_presses(Startup *state)
{
    if (state->presses == 11) {
        state->step = 1;
        state->delay = 250000UL;
    } else
        state->reset = 1;
}

void fill_green(Startup *state)
{
    word *frame;
    word i;
    prepare_frame(&frame);
    for (i = 0; i < 20; i++) {
        frame[i] = 0;
        i++;
        frame[i] = 0xf0;
    }
    report_length = 20;
    submit_frame(frame, &report_length, 0x80);
}

void show_first_light(Startup *state)
{
    word *frame;
    prepare_frame(&frame);
    frame[0] = 0;
    frame[1] = 15;
    frame[2] = 0;
    frame[3] = 0;
    frame[4] = 0;
    frame[5] = 0;
    frame[6] = 0;
    frame[7] = 0;
    report_length = 20;
    submit_frame(frame, &report_length, 0x80);
}

void flash_step(Startup *state)
{
    word index;
    if (state->flashes < 11) {
        if (!((state->flashes + 1) & 1))
            lights_off();
        else {
            index = 1;
            status_update(light_number(&index), 0xfff);
        }
        state->flashes++;
        state->delay = 250000UL;
    } else {
        state->step = 3;
        state->delay = 250000UL;
    }
}

/* Both lights on the physical slot turn green at or above the threshold.
 * In the display frame slot zero comes last in each bank. */
#define LIGHT_PAIR(n) \
    if (state->cards->count[n] >= minimum) { \
        frame[8 - 2*(n)] = 0; \
        frame[9 - 2*(n)] = 0xf0; \
        frame[18 - 2*(n)] = 0; \
        frame[19 - 2*(n)] = 0xf0; \
    }

void count_lights(Startup *state, word minimum)
{
    word *frame;
    word i;
    scan_slots(0x5f, state->cards, 0, 0);
    lights_off();
    prepare_frame(&frame);
    for (i = 0; i < 5; i++) {
        LIGHT_PAIR(i)
    }
    report_length = 20;
    submit_frame(frame, &report_length, 0x80);
    state->delay = 1000000UL;
}

word classify_press(PinEvent *pins, word startup)
{
    unsigned long remaining;
    if ((word)pins->changed & (1u << BUTTON_PIN)) {
        if (press_allowed() == 1) {
            if (startup == 1) {
                remaining = 1000000UL;
                while (!rom_PioGet(BUTTON_PIN) && remaining) {
                    wait_cycle();
                    remaining--;
                }
                return !remaining ? 2 : 1;
            }
            if (rom_TimeGet32() - button_time > 750000UL) {
                button_time = rom_TimeGet32();
                return 1;
            }
            return 3;
        }
        return 3;
    }
    return 3;
}

word press_allowed(void)
{
    time_low = rom_TimeGet48(&time_high);
    now[0] = (word)time_low;
    now[1] = time_low >> 16;
    now[2] = time_high;
    next_debounce[0] = last_press[0];
    next_debounce[1] = last_press[1];
    next_debounce[2] = last_press[2];
    rom_TimeIncrement48(next_debounce, 50000);
    if (rom_TimeCmp48LT(next_debounce, now) == 1) {
        last_press[0] = now[0];
        last_press[1] = now[1];
        last_press[2] = now[2];
        return 1;
    }
    return 0;
}

word read_power(Access *event)
{
    word level;
    if (event->handle == 0x1c) {
        if (!power_level(&level)) {
            register word cid = event->connection;
            register word handle = event->handle;
            register word *reply = &level;
            rom_GattAccessRsp(cid, handle, 0, 1, reply);
            return 1;
        }
        return 0;
    }
    return 0;
}
