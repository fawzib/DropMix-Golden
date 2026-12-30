/* Synthetic, deliberately scattered pin numbers, unrelated to the board.
 * Model the peripheral from transitions only. No direct view of the
 * transport's proposed register, data, mode or returned value. */
#ifndef GOLDEN_TEST_PIO_MODEL_H
#define GOLDEN_TEST_PIO_MODEL_H
#include <pio.h>
#include "../firmware/csr_pio.h"
#define TEST_CS  (UINT32_C(1)<<31)
#define TEST_CLK (UINT32_C(1)<<1)
#define TEST_OUT (UINT32_C(1)<<17)
#define TEST_IN  (UINT32_C(1)<<0)
#define TEST_DRIVE (TEST_CS|TEST_CLK|TEST_OUT)
static uint32_t lines=TEST_CS|TEST_OUT, directions=TEST_DRIVE;
static unsigned pin_reads, pin_sets, transactions, bad_read, edges, rising;
static Octet addr, data_out, data_in;
static bool injecting, lose_write;
static unsigned lose_preflight, lost_at;
static unsigned direction_reads, us_per_pio;
static unsigned pio_calls(void) { return direction_reads+pin_reads+pin_sets; }

uint32 PioGetDirs(void) {
    ++direction_reads;
    if ((lose_preflight==57 && hw.size==1 && !hw.tx) ||
        (lose_preflight==58 && hw.cleanup)) {
        lose_preflight=0;
        lost_at=pin_sets;
        return directions ^ TEST_CLK;
    }
    return directions;
}

uint32 PioGets(void) {
    if (++pin_reads==bad_read) {
        injecting=true;
        return lines ^ TEST_CLK;
    }
    return lines;
}

void PioSets(uint32 mask,uint32 value) {
    assert(!(mask & ~TEST_DRIVE) && !(value & ~mask));
    uint32_t prev=lines;
    lines=(prev & ~mask) | value;
    ++pin_sets;
    if (injecting) {
        /* Only deselect and restore idle allowed after a bad sample. */
        assert(lines & TEST_CS);
        return;
    }
    if ((prev ^ lines) & TEST_CS) {
        assert(!((prev|lines)&TEST_CLK));
        if (!(lines&TEST_CS)) {
            edges=addr=data_out=0;
            data_in=0xab; /* junk on reads of a write register */
        } else {
            assert(edges==16);
            ++transactions;
            if (addr&1) assert(!data_out);
            else {
                assert(model_spi(addr,data_out,&data_in));
                if (lose_write && hw.tx && hw.size==15 && hw.fifo[1]==0x21)
                    bad_read=pin_reads+1;
            }
        }
    }
    if ((prev ^ lines) & TEST_OUT) assert(!((prev|lines)&TEST_CLK));
    if ((prev ^ lines) & TEST_CLK) {
        assert(!(lines&TEST_CS) && !((prev^lines)&TEST_OUT));
        if (lines&TEST_CLK) {
            assert(edges<16);
            ++rising;
            Octet *p=edges<8 ? &addr : &data_out;
            *p=(Octet)(*p*2u + ((lines&TEST_OUT) ? 1u : 0u));
            ++edges;
        } else {
            if (edges==8 && (addr&1)) assert(model_spi(addr,0,&data_in));
            lines &= ~TEST_IN;
            if (edges>=8 && edges<16 && (data_in & (1u << (15u-edges)))) lines |= TEST_IN;
        }
    }
}

static void install_pio(BoardIO *driver) {
    GoldenSpiPins pins={31,1,17,0};
    (void)model_install;
    hw.air=driver->exchange_v;
    hw.clock=driver->current;
    model_reset();
    assert(!golden_csr_pio_attach(NULL,model_ready));
    assert(!golden_csr_pio_attach(&pins,NULL));
    const unsigned reserved[]={2,15,18,20,21,22,23,24,25,32};
    for (unsigned pin=0;pin<4;pin++) {
        for (unsigned j=0;j<4+sizeof(reserved)/sizeof(reserved[0]);j++) {
            GoldenSpiPins invalid=pins;
            unsigned *list[]={&invalid.nss,&invalid.sck,&invalid.mosi,&invalid.miso};
            if (j==pin) continue;
            *list[pin]=j<4 ? *list[j] : reserved[j-4];
            assert(!golden_csr_pio_attach(&invalid,model_ready));
        }
    }
    assert(golden_csr_pio_attach(&pins,model_ready));
    pins=(GoldenSpiPins){0,1,3,4};
    assert(!golden_csr_pio_attach(&pins,model_ready));
    driver->exchange_v=slrc610_exchange;
    assert(!pin_reads && !pin_sets && !hw.transfers);
}

static bool pio_fault_checks(Field *candidate,const Field *original,unsigned fault_at) {
    assert(fault_at<=58);
    if (!fault_at) return false;
    if (fault_at<=49) {
        bad_read=pin_reads+1+fault_at; /* preflight, 16 triples, idle */
    } else if (fault_at<=54) {
        uint32_t masks[]={TEST_CS,TEST_OUT,TEST_CLK,TEST_IN};
        assert(fault_at>=51);
        directions=TEST_DRIVE ^ masks[fault_at-51];
    } else if (fault_at==55) lines=TEST_CS|TEST_CLK;
    else if (fault_at==56) lines=0;
    else lose_preflight=fault_at;
    assert(!board_game_card(candidate,0));
    assert(slrc610_faulted() && hw.sent==(fault_at==58));
    if (fault_at<=49) {
        assert(injecting && (lines&TEST_DRIVE)==(TEST_CS|TEST_OUT));
    } else if (fault_at<=56) assert(!pin_sets && !hw.transfers);
    else assert(lost_at && lost_at==pin_sets);
    unsigned at=pin_sets;
    lines=TEST_CS|TEST_OUT;
    directions=TEST_DRIVE;
    assert(!board_game_card(candidate,0) && pin_sets==at);
    assert(board_game_card(original,21211)==21211);
    assert(!board_enable_nfc(3,true,true));
    board_prepare_update(4);
    board_tick(5,true,false);
    assert(board_nfc_stopped() && pin_sets==at);
    return true;
}
#endif
