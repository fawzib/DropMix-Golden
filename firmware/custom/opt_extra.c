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
    rom_PioSetModes(0x901a0UL, enabled == 1 ? 16 : 0);
    if (enabled != 1) {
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
    /* PR03 waits one NOP per sample but never expires. Bound a missing
     * completion on both the reader and lights by 16-bit wrap, including
     * panel setup and field shutdown outside the tag command itself. */
    while (!*completion && ++limit) wait_cycle();
    *(volatile word *)0xe823 = 0;
    bus_busy = 0;
    return !!limit;
}

word send(word *data, word length, word sync)
{
    /* Avoid resetting an active transfer, including the reader burst. */
    if (!bus_busy) {
        peripheral_disable();
        peripheral_enable();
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
    word i = 0, n = 0, high, low;
    do {
        high = rx_box[n] >> 8;
        low = rx_box[n++] & 255;
        if (i) data[i++] = low;
        data[i++] = high;
    } while (i < length + 1);
    byte_index = i;
    rx_index = n;
}

void peripheral_unpack(word *data, word length)
{
    word i;
    for (i = 0; i < length; i++)
        *data++ = rx_box[i] >> 8;
    byte_index = i;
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
    word start = 2;
    word end = 22;
    if (light != ALL && light) {
        start = 2 * light;
        end = start + 2;
    } else light_index = FRAME_SIZE;
    do {
        light_frame[start++] = (color >> 8) & 15;
        light_frame[start++] = color;
    } while (start < end);
    submit_lights(light_frame, 22);
}

/* Keep the frame and packet loops in this size-optimized unit to fit
 * the panel cue. PR03 callers only use light_index after submission. */
void submit_frame(register word *frame, register word *length, register word command)
{
    word n = *length;
    if (n > FRAME_SIZE)
        *length = n = FRAME_SIZE;
    light_frame[0] = command;
    light_frame[1] = n;
    for (word i = 0; i < n; i++)
        light_frame[i + 2] = *frame++;
    submit_lights(light_frame, n + 2);
    light_index = n;
}

void clear_frame(void)
{
    word i;
    for (i = 0; i < 22; i++)
        light_frame[i] = 0;
    light_index = i;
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
        case IDLE: status_step(); return; /* No pending PR03 animation to advance. */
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
    status_update(light_number(&alternate_end), 0x00f);
    alternate_end = alternate_end ? 0 : 9;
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
            next < 0xfffd && (next | 1) != 15) {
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
    word i;
    if (stored_settings.count) {
        word resolvable = is_resolvable_address((PeerAddress *)address);
        for (i = 0; i < stored_settings.count; i++) {
            if (resolvable == 1) {
                if (rom_SMPrivacyMatchAddress(address,
                        stored_settings.slots[i].opaque, 1, 8) >= 0)
                    return i+1;
            } else if (!rom____libgatt_lib_db_3902(stored_settings.slots[i].peer, address, 5))
                return i+1;
        }
    }
    return 0;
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

/* Board NFC action 7 requests both radio families. The private mask is wider than a game
 * command byte. Reserve the first 50 center words for five game records. */
enum { UID = 79, BLOCK = 87, CARD = 91, TARGET = 93, PREVIEW = 67, REQUEST = 103, RESPONSE = REQUEST+8, TYPE = RESPONSE+8,
       OLD_COUNT = TYPE+11, OLD_MASK, OLD_CMD, TID, EPC = TID+12, ORIGINAL = EPC+12, IMAGE = ORIGINAL+12 };
enum { PROBE = 1, ARM, COMMIT, CANCEL, NATIVE_PROBE, APPROVE, DUAL };
enum { BUSY = 1, REVIEW, ARMED, AUTHORIZED, WRITTEN, NO_TAG, BAD_READ, CHANGED, UNVERIFIED, LOCKED = 12,
       UNSUPPORTED = 13, MULTIPLE, READBACK, MODEL_UNREAD, WRITE_STOPPED };
#define CENTER scan_buffer.slots[2]
#define PANEL 0x104
/* unpack_record keeps both bytes local. No other PR03 routine uses
 * these scratch words. Keep the one-read mode reply separate from the
 * latest game opcode, reader recovery, card buffers and button reads. */
#define scan_mode low_byte
#define mode_ack high_byte
enum { EXTENDED = 1, RADIO_FAULT = 2 };
#define SESSION (scan_context.options[0] == 0xd702)
#define status_code CENTER[RESPONSE+1]
#define family CENTER[TYPE]
#define native_probe (CENTER[REQUEST+3] >= NATIVE_PROBE)
/* The radio helpers run before or after the native inventory loop. */
#define reply_size inventory.max_retries
#define dual_probe (CENTER[REQUEST+3] == DUAL)
#define send_size inventory.rounds
#define expected inventory.result

#include "game.h"

void status_step(void)
{
    word *frame;
    word length;
    prepare_frame(&frame);
    if (mode == IDLE) {
        /* Only the empty panel can use the paired center LEDs. Opening
         * a game link resets alternate_end before the first blue frame. */
        light_timer = 0;
        if (!SESSION || status_code != NO_TAG) return;
        frame[4] = frame[14] = 0x10;
        frame[5] = frame[15] = (alternate_end ^= 15);
    } else {
        word *pair = frame + 2 * (4 - position);
        pair[0] = pair[10] = 15;
        pair[1] = pair[11] = 0xfff;
    }
    length = FRAME_SIZE;
    submit_frame(frame, &length, FRAME_COMMAND);
    if (mode == IDLE) return;
    if (position) {
        position--;
        period = 200000UL;
        light_timer = arm_light_timer(1, &period);
    } else {
        period = 0;
        mode = IDLE;
    }
}

void open_game(word *cid, word flags)
{
    /* Golden reapplies the preference on reconnect. Keep a pending
     * register check until it passes, even across reader_start. */
    scan_mode &= RADIO_FAULT;
    mode_ack = 0;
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
    word flags = settings->subscriptions;
    report_enabled = flags & 1;
    status_enabled = (flags >> 1) & 1;
    button_enabled = (flags >> 2) & 1;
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
    word cid = event->connection;
    word *response = &reply_byte;
    word size = 1;
    if (SESSION) {
        response = CENTER+RESPONSE;
        size = native_probe && family >= 2 ? 19 : 9;
    } else {
        /* PR03 echoes the latest command after the single pending reply. */
        reply_byte = mode_ack ? mode_ack : opcode;
        mode_ack = 0;
    }
    rom_GattAccessRsp(cid, 0x1f, 0, size, response);
}

/* PR03 uses the same flag and response handle for the first two queries.
 * open_game, restore_subscriptions and GAME writes set each flag to 0 or 1.
 * Shift it into the indication bit to make room for the one-read reply. */
word get_report_cccd(Access *event)
{
    word cid = event->connection;
    cccd[0] = report_enabled << 1;
    cccd[1] = 0;
    rom_GattAccessRsp(cid, 0x22, 0, 2, cccd);
    return 1;
}

word get_status_cccd(Access *event)
{
    word cid = event->connection;
    cccd[0] = report_enabled << 1;
    cccd[1] = 0;
    rom_GattAccessRsp(cid, 0x22, 0, 2, cccd);
    return 1;
}

word get_button_cccd(Access *event)
{
    word cid = event->connection;
    cccd[0] = button_enabled << 1;
    cccd[1] = 0;
    rom_GattAccessRsp(cid, 0x28, 0, 2, cccd);
    return 1;
}

void set_result(word *code, Reader *reader, word empty)
{
    word *out = status_bytes;
    word i, value = *code;
    result_code = value;
    for (i = 0; ; ) {
        *out++ = value >> 8;
        *out++ = value & 255;
        if (i == 5) break;
        value = empty == 1 ? 0 : reader->cards->status[i];
        i++;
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
    register word *q = button_queue;
    q[0] = q[1];
    q[1] = q[2];
    q[2] = q[3];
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
    p[0] = p[1] = 0x7b;
    p[2] = 8;
    p[3] = p[4] = 0;
    p[5] = 0x88;
    p[6] = 0xa9;
    p[7] = 15;
    p[9] = 2;
    p[10] = 0x9c;
    p[11] = 0x74;
    p[12] = 0x12;
    p[13] = 7;
}

void custom_copy(word *out, word *in, word n);
void custom_copy(register word *out, register word *in, word n)
{
    while (n--) *out++ = *in++;
}

/* tx[4] holds the failed step. GS1 HF tables 6.49/I.1
 * specify 33 bits for success, 41 for an error with an extra code byte. */
enum { NO_TX, SETUP_FAILED, START_FAILED, READ_FAILED, NO_REPLY, BAD_FRAME,
       FIFO_FAILED, BAD_ACK, TAG_ERROR };
#define write_step tx[4]
word custom_invalid(register word *r);
word custom_invalid(register word *r)
{
    write_step = BAD_FRAME;
    reply_size = r[2];
    if ((r[0] & 18) != 16) return 1;
    if (!expected) return reply_size | (r[1] & 0xe8);
    if (((r[0] & 12) ^ 12) | r[1]) return 1;
    if (expected == 5) {
        if ((word)(reply_size - 5) > 1) return 1;
        return (r[3] & 0x77) ^ 1;
    }
    return (reply_size ^ expected) | (r[3] & 0x77);
}

/* write_reg returns 0 or 1. Keep the call and return in this helper
 * so the layout checker can account for the whole register path. */
word custom_set(word address, word value);
word custom_set(word address, word value)
{
    reg = value;
    return write_reg(address, &reg) & 1;
}

/* Only addressed NFC-V Write Single Block fills all 15 FIFO bytes.
 * Timer0 sets its deadline. Keep a finite guard for a stalled timer.
 * All other frames keep the original 511 polls and never read Timer0. */
enum { V_WRITE_SIZE = 15 };
word custom_wait(void);
word custom_wait(void)
{
    for (tx[5] = send_size == V_WRITE_SIZE ? 8192 : 512; --tx[5]; ) {
        if (!read_reg(6, tx)) return 0;
        if (tx[0] & 18) return 1;
        if (send_size == V_WRITE_SIZE && (!read_reg(0x0e, &reg) || !(reg & 16))) return 0;
    }
    /* TxIRQ alone can mean silence. RxIRQ without completion is ambiguous. */
    write_step = (tx[0] & 12) == 8 ? NO_REPLY : NO_TX;
    return 0;
}

/* SETUP_FAILED selects transmit. The receiver reuses the same loop. */
word custom_fifo(void);
word custom_fifo(void)
{
    for (tx[5] = 0; tx[5] < send_size; tx[5]++)
        if (!(write_step == FIFO_FAILED ? read_reg(5, fifo+tx[5]) :
                                         write_reg(5, fifo+tx[5]))) return 0;
    return 1;
}

word custom_send(word size, word want);
word custom_send(word size, word want)
{
    send_size = size;
    expected = want;
    write_step = SETUP_FAILED;
    if (!custom_set(0, 0) || !custom_set(2, 16) ||
        !custom_set(6, 127) || !custom_set(7, 127)) return 0;
    if (!send_size) return 1; /* Idle and clear only on radio restore. */
    if (!custom_fifo()) return 0;
    write_step = START_FAILED;
    /* Start only Timer0 immediately before Transceive. */
    if (send_size == V_WRITE_SIZE &&
        (!custom_set(0x10, 0x52) || !custom_set(0x11, 0xc3) ||
         !custom_set(0x0e, 0x11))) return 0;
    if (!custom_set(0, expected ? 7 : 13)) return 0;
    write_step = READ_FAILED;
    if (!custom_wait() || !read_reg(10, tx+1) || !read_reg(4, tx+2) ||
        !read_reg(12, tx+3) || custom_invalid(tx)) return 0;
    write_step = FIFO_FAILED;
    send_size = reply_size;
    return custom_fifo();
}

/* Retain the 13 native settings at their register offsets across a
 * failed restore. Only fill_nvm shares this area. It fills every word
 * with FFFF, which cannot be a saved register byte (see scan_slot). */
#include "support.h"
/* The inventory budget and protocol change never run together. */
#define remaining_v fill_buffer[14]
#define mode_ok fill_buffer[14]
#define outcome_v fill_buffer[15]

word custom_settings(word *settings);
word custom_settings(word *settings)
{
    word i;
    for (i = 0x2c; i < 0x3a; i++) {
        /* SLRC610 table 149. LoadProtocol leaves RxSofD alone. Preserve
         * its interrupt enables and never restore live detection flags. */
        if (i == 0x34) continue;
        if (!settings) {
            if (!read_reg(i, fill_buffer+(i-0x2c))) return 0;
        } else if (!write_reg(i, settings+(i-0x2c)) || !read_reg(i, &reg) ||
                   reg != settings[i-0x2c]) mode_ok = 0;
    }
    return 1;
}

word custom_mode(word protocol);
word custom_mode(word protocol)
{
    fifo[0] = fifo[1] = protocol;
    /* Record any failure, but keep restoring later registers and idle
     * the radio even if LoadProtocol or a single readback failed. */
    mode_ok = custom_send(2, 0);
    if (protocol) {
        custom_settings(fill_buffer);
        if (!(custom_send(0, 0) & mode_ok)) return 0;
        scan_mode &= EXTENDED;
    } else if (mode_ok) {
        custom_tune(fifo);
        custom_settings(fifo);
    }
    return mode_ok;
}

word custom_exit(word outcome);
word custom_exit(word outcome)
{
    outcome_v = outcome;
    /* Retry only native setup and cleanup, never the tag operation. */
    if (custom_mode(7) || custom_mode(7)) return outcome_v;
    /* Remember the requested mode. An incomplete probe may refresh,
     * but a possible write must stop for a new review and approval. */
    scan_mode |= RADIO_FAULT;
    return outcome_v == WRITTEN || outcome_v == UNVERIFIED ? UNVERIFIED : MULTIPLE;
}

/* A completed transmission with no reply is distinct from a reader error.
 * A CRC error, truncated reply or missing TxIRQ cannot prove an empty slot. */
word custom_noise(void);
word custom_noise(void)
{
    if (write_step != NO_REPLY || !read_reg(10, &reg)) return 1;
    return reg;
}

word custom_poll(void);
word custom_poll(void)
{
    fifo[0] = 0x26;
    fifo[1] = 1;
    if (custom_send(3+((fifo[2]+7) >> 3), 10)) {
        if (!fifo[0] && fifo[9] == 0xe0) return REVIEW;
    } else {
        if (!custom_noise()) return NO_TAG;
        if (write_step == BAD_FRAME && (tx[1] & 4)) return MULTIPLE;
    }
    return BAD_READ;
}

/* Inventory, Reset to Ready and Write leave the UID at fifo[2..9].
 * Only a successful read overwrites those bytes. */
word custom_read(void);
word custom_read(void)
{
    fifo[10] = 1;
    fifo[0] = 0x62;
    fifo[1] = 0x20;
    if (!custom_send(11, 6)) return BAD_READ;
    return fifo[0];
}

word custom_equal(word *a, word *b, word size);
word custom_equal(word *a, word *b, word size)
{
    while (size--)
        if (*a++ != *b++) return 0;
    return 1;
}

/* ISO 15693 Stay Quiet is temporary, ending with field removal. An
 * answered inventory can mask a weaker tag. Ask again without that tag. */
word custom_quiet(void);
word custom_quiet(void)
{
    fifo[0] = 0x22;
    fifo[1] = 2;
    if (custom_send(10, 1)) return BAD_READ;
    return custom_noise();
}

/* Collision and silence leave the transmitted mask in fifo. Split on
 * the next UID bit, testing zero first. A successful poll consumes it.
 * Mute the selected tag before restarting from the root. */
word custom_find(void);
word custom_find(void)
{
    register word *part;
    register word code;
    fifo[2] = 0;
    while (remaining_v) {
        remaining_v--;
        code = custom_poll();
        if (code == MULTIPLE && fifo[2] < 56) {
            if (!(fifo[2] & 7)) fifo[3 + (fifo[2] >> 3)] = 0;
            fifo[2]++;
        } else if (code == NO_TAG && fifo[2]) {
            part = fifo + 3 + ((fifo[2]-1) >> 3);
            word bit = 1u << ((fifo[2]-1) & 7);
            if (*part & bit) return BAD_READ;
            *part |= bit;
        } else return code;
    }
    return BAD_READ;
}

word custom_block(word *p);
word custom_block(register word *p)
{
    p[0] = p[1] = 0;
    if (fifo[2] == 'D' && fifo[3] == 'G') {
        p[0] = fifo[4];
        p[1] = fifo[5];
    }
    return fifo[1] ? LOCKED : REVIEW;
}

void custom_capture(word *uid);
void custom_capture(register word *uid)
{
    custom_copy(uid+2, fifo+2, 8);
}

/* Restore four UID bytes after Read for Stay Quiet, or all eight
 * after inventory for the addressed reset and write. */
void custom_back(word *data, word n);
void custom_back(register word *data, register word n)
{
    custom_copy(fifo+2, data+2, n);
    fifo[0] = 0x22;
}

/* Stay Quiet has no acknowledgement. Reject an identity seen twice. */
word custom_seen(word *id);
word custom_seen(register word *id)
{
    for (inventory.index = inventory.count; inventory.index; inventory.index--)
        if (custom_equal(id, id - 10 * inventory.index, 8)) return 1;
    return 0;
}

word custom_records(word *data);
word custom_records(word *data)
{
    register word code;
    remaining_v = 256;
    data += 10 * inventory.count;
    for (;;) {
        code = custom_find();
        if (code == NO_TAG) return 0;
        if (code != REVIEW || inventory.count == 35) return BAD_READ;
        custom_capture(data);
        if (custom_read()) return BAD_READ;
        custom_block(data);
        custom_back(data, 4);
        if (custom_quiet()) return BAD_READ;
        if (data[0] | data[1]) {
            data[2] = data[0];
            data[3] = data[1];
            /* Unity reads bytes 2..9 only. Fold the manufacturer into
             * the 48-bit serial. UID[7] is always E0. Keep the
             * manufacturer separately for the full record. */
            data[0] = data[8];
            data[1] = 0xe0;
            data[8] ^= fifo[2];
            data[9] = fifo[3];
            if (custom_seen(data+2)) return BAD_READ;
            data += 10;
            inventory.count++;
        }
    }
}

word custom_card(void);
word custom_vscan(word *data);
word custom_vscan(word *data)
{
    /* Share the radio transition between Extended inventory and a panel
     * request. The saved register map skips 34h, leaving word 8 free to
     * hold the record pointer until setup finishes. Null selects the panel. */
    fill_buffer[8] = (word)data;
    if (!custom_settings(0)) return BAD_READ;
    if (!custom_mode(0)) return custom_exit(BAD_READ);
    return custom_exit(fill_buffer[8] ? custom_records((word *)fill_buffer[8]) : custom_card());
}

word custom_stack(word *data, word result);
word custom_stack(word *data, word result)
{
    /* The center workspace belongs to Clone Card until it leaves. */
    if (SESSION) return result;
    /* For a non-detail scan A002 is the sole error. Zero, NO_CARDS
     * and the 35-record limit all still require the NFC-V check. */
    if (result != 0xa002 && !custom_vscan(data))
        return inventory.count ? 0 : NO_CARDS;
    inventory.count = 0xff;
    return 0xa002;
}

word custom_write(void);
word custom_write(void)
{
    custom_copy(CENTER+BLOCK, fifo+2, 4);
    if (CENTER[REQUEST+2] == PROBE) {
        custom_copy(CENTER+PREVIEW, CENTER+UID, 12); /* Eight UID bytes plus the old block. */
        return custom_block(CENTER+RESPONSE+2);
    }
    if (fifo[1]) return LOCKED;
    if (!custom_equal(CENTER+UID, CENTER+PREVIEW, 12)) return CHANGED;
    custom_back(CENTER+UID-2, 8);
    fifo[1] = 0x21;
    /* custom_read left block 1 in fifo[10]. */
    custom_copy(fifo+11, CENTER+CARD, 4);
    /* SLRC610 Timer0, manual one-shot at 13.56 MHz / 64.
     * Underflow after 0x52c3 + 1 clocks (100 ms). Stop on every
     * send outcome before readback. PR03 never starts this timer. */
    if (!custom_set(0x0f, 1)) return UNVERIFIED;
    remaining_v = custom_send(V_WRITE_SIZE, 1);
    if (!custom_set(0x0e, 1) || !remaining_v || fifo[0] || custom_read() || fifo[1] ||
        !custom_equal(fifo+2, CENTER+CARD, 4))
        return UNVERIFIED;
    return WRITTEN;
}

word custom_card(void)
{
    register word result;
    fifo[2] = 0;
    result = custom_poll();
    if (result != REVIEW) return result;
    if (family >= 2) return MULTIPLE;
    family = 1;
    custom_capture(CENTER+UID-2);
    if (custom_quiet()) return BAD_READ;
    fifo[2] = 0;
    if (custom_poll() != NO_TAG) return MULTIPLE;
    custom_back(CENTER+UID-2, 8);
    fifo[1] = 0x26;
    if (!custom_send(10, 1) || fifo[0] || custom_read()) return BAD_READ;
    return custom_write();
}

/* Before a Mode 3 commit the second family must be absent. For an ISO
 * commit, do the native poll first. Cancel on an ambiguous response. */
word custom_ready(void);
word custom_ready(void)
{
    word state;
    if (!SESSION || status_code != BUSY || game_state != 4) return 0;
    status_code = MULTIPLE;
    if (scan_mode & RADIO_FAULT) return 0;
    if (dual_probe && family != 1) {
        state = custom_vscan(0);
        if (state == NO_TAG) return 1;
        if (state == REVIEW || state == LOCKED) {
            CENTER[REQUEST+5] = state;
            return 1;
        }
        status_code = state;
        return 0;
    }
    return 1;
}

void custom_scan(void);
void custom_scan(void)
{
    if (family == 1) {
        status_code = CENTER[REQUEST+2] == AUTHORIZED ? custom_vscan(0) : CENTER[REQUEST+5];
        return;
    }
    status_code = CENTER[REQUEST+2] == PROBE ? NO_TAG : CHANGED;
}

/* GAME command D8 is available only with a normal, ready connection.
 * Native probes can append the PC and four public model bytes.
 * An A6 request overwrites options, revoking the session. */
word custom_begin(word *b, word *p);
word custom_begin(register word *b, register word *p)
{
    word i;
    /* FE (non-game) and FF (unavailable) have no reportable records.
     * Neither may strand the next probe behind a nonexistent stack. */
    if (scan_timer_id || (scan_buffer.count[2] > 5 && scan_buffer.count[2] < 0xfe)) return 0;
    p[REQUEST] = 0xa3;
    p[REQUEST+1] = PANEL;
    p[REQUEST+2] = PROBE;
    p[REQUEST+3] = b[1];
    p[RESPONSE] = 0xd8;
    p[TYPE] = 0;
    p[RESPONSE+2] = p[RESPONSE+3] = 0;
    p[CARD] = 'D';
    p[CARD+1] = 'G';
    p[TARGET] = b[2];
    p[TARGET+1] = b[3];
    /* Echo all four session bytes in the reply. */
    p += RESPONSE+4;
    b += 4;
    for (i = 4; i; --i) *p++ = *b++;
    return 1;
}

word custom_action(word *b);
word custom_action(register word *b)
{
    word i;
    if (!SESSION) return 0;
    for (i = 4; i < 8; i++)
        if (b[i] != CENTER[RESPONSE+i]) return 0;
    if (b[1] == CANCEL) {
        scan_context.options[0] = 0;
        return 0;
    }
    if (status_code == REVIEW && (CENTER[TARGET] | CENTER[TARGET+1])) {
        /* Only explicit approval for this reviewed print can skip ARM. */
        if (b[1] == APPROVE && native_probe && b[2] == CENTER[TARGET] &&
            b[3] == CENTER[TARGET+1]) status_code = AUTHORIZED;
        else if (b[1] == ARM && !dual_probe) status_code = ARMED;
        return 0;
    }
    if (b[1] != COMMIT || (status_code != AUTHORIZED && status_code != READBACK)) return 0;
    /* Gameplay owns the timer. End this approval instead of echoing
     * AUTHORIZED or READBACK to a client expecting the final result. */
    if (scan_timer_id) {
        scan_context.options[0] = 0;
        return 0;
    }
    CENTER[REQUEST+2] = status_code; /* Save the COMMIT phase before incoming sets BUSY. */
    /* Zero in place of the already approved nonzero print requests
     * diagnostics. A3 ignores this request scratch word. */
    CENTER[REQUEST+6] = b[2] | b[3];
    return 1;
}

void incoming(Access *event)
{
    register word length = event->length;
    register word *b = event->payload;
    opcode = b[0];
    if (opcode != 0xd8) {
        game_parse(b, length);
        return;
    }
    /* A new D8 supersedes any unread reply, even if malformed or busy.
     * A1-A6 above still schedule the normal game work immediately. */
    mode_ack = 0;
    if (length != 8) return;
    if ((b[1] | 1) == 9 && !SESSION) {
        /* A mode selection cannot bypass a pending radio check. */
        scan_mode = (scan_mode & RADIO_FAULT) | (b[1] & EXTENDED);
        mode_ack = 0xb0 + b[1];
        return;
    }
    if (b[1] == PROBE || (b[1] | 2) == DUAL) {
        if (!custom_begin(b, CENTER)) {
            /* The app discarded its old token on refresh. Retire that
             * review, preserving a queued panel operation and A6 data. */
            if (SESSION && !(scan_timer_id && last_command == 0xd8)) scan_context.options[0] = 0;
            /* D8 would advertise a legacy writer to the new app. */
            opcode = 0;
            return;
        }
        scan_context.options[0] = 0xd702;
    } else if (!custom_action(b)) return;
    status_code = BUSY;
    CENTER[OLD_COUNT] = scan_buffer.count[2];
    CENTER[OLD_MASK] = scan_context.mask;
    CENTER[OLD_CMD] = scan_context.command;
    last_command = opcode;
    game_parse(CENTER+REQUEST, 8);
}

void align_bits(word *data, word size)
{
    /* Read the next byte before advancing, including the final carry. */
    while (size--) {
        *data = ((*data << 1) | (data[1] >> 7)) & 255;
        data++;
    }
}

word detail_if_selected(word *data, word *handle, word *id, word *target)
{
    word i, n;
    /* wait_pin can time out with IRQ set by its final sample. */
    if (request_handle(handle) || irq) {
        if (target) {
            for (i = 0; i != 6; i++)
                if ((target[i] ^ id[i]) & 255) return 0;
        }
        if (!read_reg(5, &tx[0]) || !read_reg(5, &tx[1])) return 0;
        /* read_reg returns one byte per successful transfer. */
        *handle = tx[1] | (tx[0] << 8);
        /* A panel request reads the 12-byte TID. Native A6 reads 32 User bytes. */
        if (!target) {
            tx[1] = 0x80;
            tx[2] = 0;
            tx[3] = 0x60;
            n = 12;
        } else {
            tx[1] = 0xc0;
            tx[2] = 1;
            tx[3] = 0;
            n = 32;
        }
        if (read_detail(handle) || irq) {
            for (i = 0; i <= n; i++)
                if (!read_reg(5, &data[i])) return 0;
            if (!target && ((data[0] & 128) || !read_reg(10, &reg) || reg)) return 0;
            align_bits(data, n);
            return 1;
        }
    }
    return 0;
}

word inventory_round(word slots)
{
    enable_bit();
    set_receiver(0);
    fifo[0] = 0x8e;
    /* Only 0 (probe) or 16, 32, 64 and 128 windows reach this call. */
    fifo[1] = slots == 0 ? 0 : slots <= 32 ? 2 : 3;
    fifo[2] = slots & (32 | 128) ? 128 : 0;
    fifo[2] |= (check_bits(fifo, 17) & 31) << 2;
    /* Never launch a truncated poll. A failed launch cannot establish
     * an empty field, even if three unconsumed FIFO bytes look like a reply. */
    if (!write_reg(5, fifo) || !write_reg(5, fifo+1) || !write_reg(5, fifo+2)) return 2;
    fifo[0] = 7;
    if (!write_reg(0, fifo)) return 2;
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

/* Only inventory_round calls this entry. PR03's 17-bit 8E command has
 * five inputs. Keep the full PR03 results, including the unused high bits. */
word check_bits(word *bytes, word length)
{
    (void)length;
    if (!bytes[1]) return 0x1a42;                         /* probe */
    if (bytes[1] == 2) return bytes[2] ? 0x1ac6 : 0x1aef; /* 32 / 16 */
    return bytes[2] ? 0x1a94 : 0x1abd;                    /* 128 / 64 */
}

word custom_restore(void);
word custom_restore(void)
{
    register word *p = CENTER;
    scan_context.mask = p[OLD_MASK];
    scan_context.command = p[OLD_CMD];
    last_command = 0;
    scan_buffer.count[2] = p[OLD_COUNT];
    return scan_buffer.status[2];
}

/* Report the public model and at most four EPC bytes, before the serial.
 * On short records the FIFO may contain CRC bytes after the declared EPC. */
void custom_public(word *p);
void custom_public(register word *p)
{
    word i;
    word n = (p[EPC-TYPE] >> 2) & 62;
    word valid = p[REQUEST+4-TYPE];
    /* Keep the print independent of chip support. */
    *p = 2;
    p[1] = p[EPC-TYPE];
    p[2] = p[EPC-TYPE+1];
    if (p[EPC-TYPE] == 0x28) {
        p[RESPONSE+2-TYPE] = p[EPC-TYPE+4];
        p[RESPONSE+3-TYPE] = p[EPC-TYPE+5];
    }
    /* NXP ILT / ILT-M. Ignore only model subversion bits 10..7. */
    if (p[TID-TYPE] != 0xe2) valid = 0;
    else if (valid && !p[TID-TYPE+1] && (p[TID-TYPE+2] & 0xf8) == 0x68 &&
             (p[TID-TYPE+3] & 0x7e) == 2)
        *p = 3 + (p[TID-TYPE+3] & 1);
    for (i = 0; i < 4; ++i, ++p) {
        p[3] = valid ? p[TID-TYPE] : 0;
        p[7] = i < n ? p[EPC+2-TYPE] : 0;
    }
}

/* Standard single-word BlockWrite. Address only EPC words 1 through 6.
 * Keep the handle aligned with the four-bit end of the command. */
void custom_payload(word *d);
void custom_payload(register word *d)
{
    fifo[3] = 0x10 | (d[0] >> 4);
    fifo[4] = (d[0] << 4) | (d[1] >> 4);
    fifo[5] = (d[1] << 4) | (inventory.handle >> 12);
    fifo[6] = inventory.handle >> 4;
    fifo[7] = inventory.handle << 4;
}

word custom_success(word *f);
word custom_success(register word *f)
{
    /* The error flag adds one byte ahead of the 16-bit handle. Keep
     * the FIFO intact for a diagnostic report, including the last bit. */
    word error = f[0] >> 7;
    write_step = BAD_ACK;
    if (error != reply_size - 5) return 0;
    f += error;
    if (((((f[0] << 8) | f[1]) << 1) | (f[2] >> 7)) != inventory.handle) return 0;
    if (!error) return 1;
    tx[1] = ((f[-1] << 1) | (f[0] >> 7)) & 255;
    write_step = TAG_ERROR;
    return 0;
}

/* Status 17 reports the failing word, step and reader diagnostics. */
word custom_fault(void);
word custom_fault(void)
{
    if (!native_probe) return UNVERIFIED;
    CENTER[RESPONSE+2] = inventory.index;
    if (write_step >= BAD_FRAME) custom_copy(CENTER+TYPE+7, tx, 4);
    /* Only custom_success has a complete 5/6-byte FIFO. On failure
     * reuse the reviewed PC/model fields, never expose a partial read
     * (it could still contain the outgoing command). No extra RF work. */
    if (write_step >= BAD_ACK && !CENTER[REQUEST+6]) {
        write_step += 16;
        custom_copy(CENTER+TYPE+1, fifo, reply_size);
    }
    CENTER[RESPONSE+3] = write_step;
    return WRITE_STOPPED;
}

word custom_program(void);
word custom_program(void)
{
    for (inventory.index = 6; inventory.index; --inventory.index) {
        fifo[0] = 0xc7;
        fifo[1] = 0x40;
        fifo[2] = inventory.index << 4;
        custom_payload(CENTER+IMAGE + 2*inventory.index - 2);
        if (!custom_send(8, 5) || !custom_success(fifo)) return custom_fault();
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

/* Panel only. Cap the existing burst read at the 12 bytes we compare. */
word custom_size(word n);
word custom_size(word n)
{
    reply_size = n;
    return n > 12 ? 12 : n;
}

/* The declared EPC must fit in this reply, including the two PC bytes. */
word custom_epc(word n);
word custom_epc(register word n)
{
    word end = 12;
    if (n < 2 + (fifo[0] >> 3) * 2) return 0;
    while (end > n) fifo[--end] = 0;
    return 1;
}

word custom_native(word details);
word custom_native(word details)
{
    /* Preserve the optional model result across the bounded FIFO copy. */
    CENTER[REQUEST+4] = details;
    if (family == 1 || !custom_epc(reply_size)) return MULTIPLE;
    custom_copy(CENTER+EPC, fifo, 12);
    if (CENTER[REQUEST+2] == PROBE) {
        custom_public(CENTER+TYPE);
        if (!CENTER[REQUEST+4]) goto unread;
        if (family < 3) return UNSUPPORTED;
        custom_copy(CENTER+ORIGINAL, CENTER+TID, 24);
        return REVIEW;
    }
    if (!CENTER[REQUEST+4]) {
unread:
        return native_probe ? MODEL_UNREAD : MULTIPLE;
    }
    /* ORIGINAL holds the full TID followed by IMAGE. The first COMMIT checks
     * the old identifier. custom_image replaces it with the expected result,
     * so the READBACK COMMIT verifies the same tag without writing again. */
    if (family < 3 || !custom_equal(CENTER+TID, CENTER+ORIGINAL, 24)) return CHANGED;
    if (CENTER[REQUEST+2] == READBACK) return WRITTEN;
    custom_image(CENTER+TID);
    return custom_program();
}

/* The three high bits of the scan mask choose the number of inventory
 * slots and the retry budget. Preserve the factory retry and exit order. */
word scan_slot(word *mask, word *count, word *data, word *options, word detailed)
{
    /* The caller passes its local mask unchanged for the whole sweep. */
    register word selected = *mask;
    register word result = 0;

    /* A fresh field allows one native restore per later slot. Until
     * it passes, keep native play available and suppress NFC-V and writes. */
    if ((scan_mode & RADIO_FAULT) && fill_buffer[0] != 0xffff) custom_mode(7);
    if (selected == PANEL && !custom_ready()) goto finish;
    clear_irq();
    result = inventory_round(0);
    /* clear_irq and wait_pin leave this GPIO sample at zero or one. */
    if (!result && !irq && !(*read_reg_0d() & 128) && !reader_error_flag()) {
        if (selected == PANEL) {
            custom_scan();
            goto finish;
        }
        clear_irq();
        inventory.count = 0;
        result = NO_CARDS;
        goto complete;
    }
    if (selected == PANEL) {
        if (result == 2) goto finish;
        goto reply;
    }
    result = 0;
    inventory.retries = 0;
    inventory.count = 0;
    inventory.collision = 0;
    inventory.rounds = (selected & 128) ? 16u << ((selected >> 5) & 3) : 128;
    inventory.max_retries = inventory.rounds == 16 ? 10 : inventory.rounds == 32 ? 7 : 5;
    clear_irq();
    {
        inventory_round(inventory.rounds);
        inventory.index = 0;
        for (;;) {
            if (irq == 1) {
reply:
                clear_irq();
                if (*read_reg_0d() & 128)
                    inventory.collision = 1;
                else if (*read_fifo_length() == 3) {
                    inventory.handle = reply_handle();
                    wait_pin(900);
                    if (irq == 1) {
                        if (selected == PANEL) {
                            read_fifo(fifo, custom_size(*read_fifo_length()));
                            status_code = custom_native(detail_if_selected(CENTER+TID, &inventory.handle, fifo, 0));
                        } else if (*read_fifo_length() > 11) {
                            /* The first record fits below the panel workspace. A second
                             * response in the same slot invalidates a one-card review. */
                            if (inventory.count && SESSION) scan_context.options[0] = 0;
                            read_fifo(fifo, 12);
                            if (detailed) {
                                if (detail_if_selected(data, &inventory.handle, fifo + 6, options)) {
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
            if (selected == PANEL) goto finish;
            if (result) break;
            if (++inventory.index != inventory.rounds) {
                next_slot();
                continue;
            }
            if (!inventory.collision) break;
            if (inventory.retries == inventory.max_retries) {
                result = 0xa002;
                break;
            }
            inventory.collision = 0;
            inventory.index = 1;
            inventory.retries++;
            inventory_round(inventory.rounds);
        }
    }
complete:
    /* Only a healthy Extended session appends NFC-V records. */
    if (scan_mode == EXTENDED && !detailed)
        result = custom_stack(data, result);
    *count = inventory.count;
    return result;
finish:
    return custom_restore();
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
                if (press == 1) {
                    if (SESSION && status_code == ARMED) {
                        status_code = AUTHORIZED;
                        return;
                    }
                    game_button = 1;
                } else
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
        word command = last_command;
        if (command == 0xd8 && scan_timer_id) {
            /* A1-A6 just took the panel timer. Retire the displaced
             * operation before it can report BUSY forever. A6 has already
             * replaced the marker with its target. A2 leaves the old mask. */
            if (scan_context.mask == PANEL) scan_context.mask = CENTER[OLD_MASK];
            if (SESSION) scan_context.options[0] = 0;
            return;
        }
        register unsigned long duration = delay;
        register void (*callback)(word) = scan_timer;
        scan_timer_id = rom_TimerCreate(duration, 1, callback);
        /* Give the reader the first available timer. A panel request
         * may borrow one more of the ten PR03 slots for one light tick. */
        if (command == 0xd8 && !light_timer && mode == IDLE) {
            register void (*light)(word) = light_callback;
            light_timer = rom_TimerCreate(350000UL, 1, light);
        }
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
    format_hex(bytes, name+10, 2);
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
}

word advertise_tx_power(void)
{
    word advert[2];
    word power;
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

/* first is 0 or 1. Only the first chunk carries a command byte. */
word make_packet(register word *prefix)
{
    word first;
    word *out = report.result;
    word length;
    out[0] = *prefix;
    first = report.phase == START;
    length = chunk_length(&first);
    out[1] = length;
    if (first) {
        out[2] = report.command;
        select_segment();
    }
    copy_packet(out + 2 + first, (length & ~CONTINUATION) - first);
    return (length & ~CONTINUATION) + 2;
}

word begin_report(word *out, word size, word command)
{
    /* Reset the cursor and byte count exactly once. Leave segments intact. */
    report.state = 0x802;
    report.current = 0;
    report.sent = 0;
    if (size && command != 0xa0) {
        report.command = command;
        report.result = out;
        report.total = size;
        report.phase = START;
    } else {
        report.result = 0;
        report.total = 0;
        report.command = 0xa0;
        report.phase = INVALID;
    }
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
    Segment *part;
    for (part = report.part; part != report.part+5; part++) {
        if (part->length) {
            report.current = part->data;
            report.remaining = &part->length;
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
    /* send already checks bus_busy. Never unpack a previous card after
     * a timed-out burst. FF is invalid for a native game record. */
    if (send(data, length, sync)) {
        unpack_record(data, length);
        return 1;
    }
    data[0] = 0xff;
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
    if (scan_context.mask == PANEL) return;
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
    word *p = reader->cards->count;
    return !!(p[0] | p[1] | p[2] | p[3] | p[4]);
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

/* Also used by command 61. Clear only the five segment pairs. */
void prepare_report(void)
{
    Segment *part = report.part;
    report.state = 0x803;
    report.sent = 0;
    report.total = 0;
    report.command = 0xa0;
    report.phase = 1;
    do {
        part->data = 0;
        part->length = 0;
    } while (++part != report.part + 5);
}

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
    for (i = 1; i < 20; i+=2) frame[i] = 0xf0;
    report_length = 20;
    submit_frame(frame, &report_length, 0x80);
}

void show_first_light(Startup *state)
{
    word *frame;
    prepare_frame(&frame);
    /* prepare_frame already cleared all 20 bytes. */
    frame[1] = 15;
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
 * In each bank slot zero comes last. prepare_frame clears the high bytes. */
#define LIGHT_PAIR(n) \
    if (state->cards->count[n] >= minimum) { \
        frame[9 - 2*(n)] = frame[19 - 2*(n)] = 0xf0; \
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

word read_detail(word *handle)
{
    clear_irq();
    enable_bit();
    tx[0] = 0;
    write_reg(0, &tx[0]);
    read_reg(0x2e, &tx[0]);
    tx[0] &= 0xf8;
    tx[0] |= 4;
    write_reg(0x2e, &tx[0]);
    set_receiver(1);
    tx[0] = 0xc2;
    /* The caller sets the bank, word address and length in tx[1..3]. */
    tx[3] |= *handle >> 12;
    tx[4] = *handle >> 4;
    tx[5] = *handle << 4;
    for (inventory.result = 0; inventory.result < 6; inventory.result++)
        write_reg(5, tx + inventory.result);
    tx[0] = 7;
    write_reg(0, &tx[0]);
    return wait_pin(5000);
}

/* Preserve both discovery calls for event 0xa80. */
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
    case 0x3e:
        link_opened(data);
        break;
    case 0x40:
        interval_changed(data);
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
