/* PR03 application register convention. The ordinary SPI driver uses
 * the datasheet's zero read filler. This binding is for the stock
 * two-octet peripheral interface only. No direct device access here. */
#include "csr_reader.h"
#include <stddef.h>

static bool (*submit_word)(uint16_t);
static bool (*receive_word)(uint16_t *);

static bool transfer_word(Octet reg,bool write,Octet *value) {
    uint16_t request=(uint16_t)(reg*2u);
    if (write) request|=(uint16_t)((uint16_t)*value<<8);
    else request|=0xff01u;
    if (submit_word(request)) {
        /* A fixed ceiling remains effective if a clock stops.
         * The reader's frame and scan time limits are independent. */
        for (unsigned poll=0;poll<1024;++poll) {
            uint16_t reply;
            if (receive_word(&reply)) {
                if (!write) *value=(Octet)(reply>>8);
                return true;
            }
        }
    }
    slrc610_bus_lost();
    return false;
}

bool golden_csr_reader_attach(const GoldenReaderPort *port) {
    if (!port || !port->submit || !port->receive || !port->ready) return false;
    SlrcBus bus={NULL,transfer_word,port->ready};
    if (!slrc610_attach(&bus)) return false;
    submit_word=port->submit;
    receive_word=port->receive;
    return true;
}

/* The native caller supplies the bus lease and the nonblocking start.
 * Never consume or acknowledge an earlier owner's completion. */
static const GoldenReaderMailbox *box;

static bool stage_word(uint16_t request) {
    if (*box->busy || *box->done) return false;
    *box->request=request;
    *box->length=2;
    *box->options=0;
    return box->start() && *box->busy==1;
}

static bool finish_word(uint16_t *reply) {
    uint16_t done=*box->done;
    if (*box->busy!=1 || done>1) {
        slrc610_bus_lost();
        return false;
    }
    if (!done) return false;
    *reply=*box->reply;
    *box->done=0;
    *box->busy=0;
    return true;
}

bool golden_csr_mailbox_attach(const GoldenReaderMailbox *port) {
    if (!port || !port->busy || !port->done || !port->request || !port->length ||
        !port->options || !port->reply || !port->start || !port->ready) return false;
    GoldenReaderPort adapter={stage_word,finish_word,port->ready};
    if (!golden_csr_reader_attach(&adapter)) return false;
    box=port;
    return true;
}
