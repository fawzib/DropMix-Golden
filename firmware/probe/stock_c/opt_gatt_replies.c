#include "gatt_replies.h"

word read_multiple(AttributeChannel *channel, AttributeReply *reply)
{
    word found = 0xffff;
    word **cursor;
    word *output;
    word handle;
    word remaining = channel->request - channel->cursor + channel->request_size;
    word available;
    Attribute *entry;

    if (remaining & 1) {
        rom____libgatt_lib_db_143(channel, 0x0e, 0, 0xa04);
        return 1;
    }
    available = rom____libgatt_lib_db_164(channel, 0x0f);
    if (reply) {
        if (!reply->status) {
            available = rom____libgatt_lib_db_166(channel, reply->value, reply->length);
            reply = 0;
        } else if (reply->status == 0xa43) {
            channel->cursor -= 2;
            remaining += 2;
        } else {
            rom____libgatt_lib_db_143(channel, 0x0e, reply->handle, reply->status);
            return 1;
        }
    }

    /* Check the remaining byte counts before reading the first handle.
     * PR03 places the one-time cursor setup below the dispatch loop. */
    goto start;
    do {
        handle = rom_BufReadUint16(cursor);
        if (handle < found || !entry)
            entry = rom____libgatt_lib_db_273(handle, &found);
        while (entry && found <= handle) {
            if (found == handle) {
                word status;
                if (!(rom____libgatt_lib_db_280(entry) & 2))
                    status = 0xa02;
                else
                    status = rom____libgatt_lib_db_222(channel, entry, 2);
                if (status) {
                    rom____libgatt_lib_db_143(channel, 0x0e, handle, status);
                    return 1;
                }
                if (!reply && (entry->flags & 4)) {
                    rom____libgatt_lib_db_226(channel->cid, handle, 0x8001, 0, 0, 0);
                    return 0;
                }
                available -= rom____libgatt_lib_db_282(output, entry, 0, available);
                reply = 0;
                break;
            }
            entry = rom____libgatt_lib_db_279(entry, &found);
        }
        if (entry && found <= handle) {
            remaining -= 2;
        } else {
            rom____libgatt_lib_db_143(channel, 0x0e, handle, 0xa01);
            return 1;
        }
        continue;
start:
        cursor = &channel->cursor;
        output = channel->response;
        entry = 0;
    } while (remaining && available);
    rom____libgatt_lib_db_165(channel);
    return 1;
}

/* The same first pass may forward several fragments. Defer the final
 * response until the application has handled all of them. */
static inline void forward_fragment(word cid, word handle, PreparedWrite *write,
                                    word *fragment, word *deferred)
{
    rom____libgatt_lib_db_226(cid, handle, 2, write->offset, write->length, fragment);
    *deferred = 1;
}

word execute_writes(AttributeChannel *channel, AttributeReply *reply)
{
    Attribute *entry = 0;
    word found = 0xffff;
    word *data;
    word result;
    PreparedWrite *write;
    word deferred;
    word status;
    PreparedWrite *pending;
    if (reply)
        channel->cursor = channel->request + 1;
    switch (rom_BufReadUint8(&channel->cursor)) {
    case 0: /* Cancel the queued writes. */
        status = 0;
        goto clear;
    case 1: /* Execute the queued writes. */
        if (reply) {
            status = reply->status;
            if (status && status != 0xa43)
                break;
        }
        pending = &channel->pending;
        write = pending;
        deferred = 0;
        status = 0;
        while (write && !status) {
            if (write->handle < found || !entry)
                entry = rom____libgatt_lib_db_273(write->handle, &found);
            data = write->data;
            while (entry && found <= write->handle && !status) {
                if (found == write->handle) {
                    if (!reply) {
                        if (entry->flags & 4) {
                            word *fragment = 0;
                            if (write->length) {
                                rom____libgatt_lib_db_288(write_fragment, data,
                                    write->length, write->offset);
                                fragment = write_fragment;
                            }
                            forward_fragment(channel->cid, found, write,
                                fragment, &deferred);
                        }
                    } else {
                        status = reply->status;
                        if (status == 0xa43) {
                            status = rom____libgatt_lib_db_271(&entry, write);
                            if (status)
                                break;
                        }
                    }
                }
                entry = rom____libgatt_lib_db_279(entry, &found);
            }
            write = rom____libgatt_lib_db_291(channel, write);
        }
        if (deferred) {
            rom____libgatt_lib_db_226(channel->cid, 0, 0x4000, 0, 0, 0);
            return 0;
        }
        /* No application response is pending. Apply local writes once. */
        if (!reply) {
            found = 0xffff;
            entry = 0;
            while (pending && !status) {
                if (pending->handle < found || !entry)
                    entry = rom____libgatt_lib_db_273(pending->handle, &found);
                result = 0;
                while (entry && found <= pending->handle) {
                    if (found == pending->handle) {
                        result = rom____libgatt_lib_db_271(&entry, pending);
                        if (result)
                            break;
                    }
                    entry = rom____libgatt_lib_db_279(entry, &found);
                }
                pending = rom____libgatt_lib_db_291(channel, pending);
                status = result;
            }
        }
clear:
        rom____libgatt_lib_db_290(channel);
        break;
    default:
        status = 0xa04;
        break;
    }
    if (!status) {
        rom____libgatt_lib_db_164(channel, 0x19);
        rom____libgatt_lib_db_165(channel);
    } else {
        rom____libgatt_lib_db_143(channel, 0x18, found, status);
    }
    return 1;
}
