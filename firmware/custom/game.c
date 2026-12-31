#include "game.h"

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

/* PR03 uses the same flag and response handle for these two queries. */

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

void handle_ack(Access *event)
{
    if (!event->handle)
        acknowledge(event->flags, 1);
}

void ack_timeout(register word timer)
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
