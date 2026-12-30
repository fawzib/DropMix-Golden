#include "game.h"

void open_game(word *cid, word flags)
{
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

void incoming(Access *event)
{
    opcode = *event->payload;
    game_parse(event->payload, event->length);
}

void game_parse(word *buffer, word length)
{
    word valid;
    scan_context.cards = &scan_buffer;
    valid = 0;
    if (length == 8) {
        switch (buffer[0]) {
        case 0xa1:
            scan_context.mask = buffer[1];
            scan_context.command = 0xa1;
            valid = 1;
            break;
        case 0xa2:
            scan_context.command = 0xfffe;
            valid = 1;
            break;
        case 0xa3:
            scan_context.mask = buffer[1];
            scan_context.command = 0xa3;
            valid = 1;
            break;
        case 0xa4:
            scan_context.mask = buffer[1];
            scan_context.command = 0xa4;
            valid = 1;
            break;
        case 0xa5:
            scan_context.mask = buffer[1];
            scan_context.command = 0xa5;
            valid = 1;
            break;
        case 0xa6:
            rom_memcpy(scan_context.options, buffer + 2, 6);
            scan_context.mask = buffer[1];
            scan_context.command = 0xa6;
            valid = 1;
            break;
        default:
            valid = 0;
        }
        if (valid == 1)
            schedule_scan(5000, 1);
        else {
            scan_context.result = 0xa001;
            set_result(&scan_context.result, 0, 1);
        }
    }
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

word game_read(Access *event)
{
    handled = 0;
    connection = event->connection;
    switch (event->handle) {
    case 0x1f: get_command(event); handled = 1; break;
    case 0x21: handled = send_report(0); break;
    case 0x22: handled = get_report_cccd(event); break;
    /* These crossed response handles are present in PR03. */
    case 0x25: handled = get_button_cccd(event); break;
    case 0x28: handled = get_status_cccd(event); break;
    case 0x24: send_status(0); handled = 1; break;
    case 0x27: get_button(event); handled = 1; break;
    default: handled = 0;
    }
    return handled;
}

void get_button(Access *event)
{
    reply_byte = button_down();
    rom_GattAccessRsp(event->connection, 0x27, 0, 1, &reply_byte);
}

void get_command(Access *event)
{
    reply_byte = opcode;
    rom_GattAccessRsp(event->connection, 0x1f, 0, 1, &reply_byte);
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
    result_code = *code;
    status_bytes[0] = result_code >> 8;
    status_bytes[1] = result_code & 255;
    if (empty == 1) {
        status_bytes[2] = 0;
        status_bytes[3] = 0;
        status_bytes[4] = 0;
        status_bytes[5] = 0;
        status_bytes[6] = 0;
        status_bytes[7] = 0;
        status_bytes[8] = 0;
        status_bytes[9] = 0;
        status_bytes[10] = 0;
        status_bytes[11] = 0;
    } else {
        status_bytes[2] = reader->cards->status[0] >> 8;
        status_bytes[3] = reader->cards->status[0] & 255;
        status_bytes[4] = reader->cards->status[1] >> 8;
        status_bytes[5] = reader->cards->status[1] & 255;
        status_bytes[6] = reader->cards->status[2] >> 8;
        status_bytes[7] = reader->cards->status[2] & 255;
        status_bytes[8] = reader->cards->status[3] >> 8;
        status_bytes[9] = reader->cards->status[3] & 255;
        status_bytes[10] = reader->cards->status[4] >> 8;
        status_bytes[11] = reader->cards->status[4] & 255;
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

void queue_button(word *state)
{
    if (queued < 5) {
        button_queue[queued] = notify_value = *state;
        queued++;
    }
    send_button();
}

void send_button(void)
{
    if (button_enabled == 1 && acknowledged == 1) {
        notify_value = button_queue[0];
        indicate(0x27, 1, &notify_value);
        shift_queue();
        queued--;
    }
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

void handle_ack(Access *event)
{
    if (!event->handle)
        acknowledge(event->flags, 1);
}

void ack_timeout(word timer)
{
    acknowledge(0, 0);
}

word *pending_settings(void)
{
    return &settings_dirty;
}

word game_write(Access *event, GameSettings *settings)
{
    handled = 0;
    settings_dirty = 0;
    connection = event->connection;
    switch (event->handle) {
    case 0x22:
        if (rom_BufReadUint16(&event->payload) & 2) {
            report_enabled = 1;
            settings_dirty = 1;
            settings->subscriptions |= 1;
        } else {
            report_enabled = 0;
            settings_dirty = 1;
            settings->subscriptions &= ~1u;
        }
        rom_GattAccessRsp(event->connection, event->handle, 0, 0, 0);
        handled = 1;
        break;
    case 0x28:
        if (rom_BufReadUint16(&event->payload) & 2) {
            button_enabled = 1;
            settings_dirty = 1;
            settings->subscriptions |= 4;
        } else {
            button_enabled = 0;
            settings_dirty = 1;
            settings->subscriptions &= ~4u;
        }
        rom_GattAccessRsp(event->connection, event->handle, 0, 0, 0);
        handled = 1;
        break;
    case 0x25:
        if (rom_BufReadUint16(&event->payload) & 2) {
            status_enabled = 1;
            settings->subscriptions |= 2;
            settings_dirty = 1;
        } else {
            status_enabled = 0;
            settings->subscriptions &= ~2u;
            settings_dirty = 1;
        }
        rom_GattAccessRsp(event->connection, event->handle, 0, 0, 0);
        handled = 1;
        break;
    case 0x1f:
        rom_GattAccessRsp(event->connection, event->handle, 0, 0, 0);
        incoming(event);
        handled = 1;
        break;
    case 0x21:
        handled = 0;
        break;
    case 0x24:
        rom_GattAccessRsp(event->connection, event->handle, 0, 0, 0);
        report_command(event);
        handled = 1;
        break;
    case 0x2a:
    case 0x2c:
    case 0x2e:
        rom_GattAccessRsp(event->connection, event->handle, 0, 0, 0);
        on_game_lights(event);
        handled = 1;
        break;
    default:
        handled = 0;
    }
    return handled;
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
