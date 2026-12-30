#include "csr_writer.h"

bool golden_csr_access(const GATT_ACCESS_IND_T *ind, uint16 inventory_handle,
                       uint16 writer_handle, const BoardPeer *owner, uint32_t now) {
    if (!ind || !inventory_handle || !writer_handle || inventory_handle==writer_handle ||
        (ind->handle!=inventory_handle && ind->handle!=writer_handle)) return false;

    /* No long transfers. Never queue a fragment or reply to an indication
     * for which the stack is not waiting. The DB excludes write commands. */
    if (!(ind->flags & (ATT_ACCESS_PERMISSION|ATT_ACCESS_WRITE_COMPLETE))) return true;
    const uint16 read=ATT_ACCESS_READ|ATT_ACCESS_PERMISSION;
    const uint16 write=ATT_ACCESS_WRITE|ATT_ACCESS_PERMISSION|ATT_ACCESS_WRITE_COMPLETE;
    bool control=ind->handle==writer_handle;
    sys_status rc=(ind->flags & ATT_ACCESS_READ) ? gatt_status_read_not_permitted
                                                : gatt_status_write_not_permitted;
    uint8 response[STATUS_BYTES];
    uint16 length=0;
    if (owner && !ind->offset) {
        BoardPeer peer=*owner;
        peer.connection=ind->cid;
        if (ind->flags==read && board_writer_read(&peer,0,response)) {
            if (control) length=STATUS_BYTES;
            else if (board_read_report(response,now,true)) length=INV_LENGTH;
            if (length) rc=sys_status_success;
        } else if (control && ind->flags==write &&
                   board_writer_write(&peer,0,true,ind->value,ind->size_value,now)) {
            rc=sys_status_success;
        }
    }
    GattAccessRsp(ind->cid,ind->handle,rc,length,length ? response : 0);
    return true;
}
