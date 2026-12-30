/* CSR101x software SPI library uses idle high. SLRC610 needs idle low.
 * Use only the native application's preconfigured, verified PIOs. */
#ifdef _WIN32
#include <stdbool.h>
#endif
#include <pio.h>
#include <stddef.h>
#include "csr_pio.h"

static uint32_t nss, sck, mosi, miso, outputs;

static bool pio_transfer(Octet address, Octet data, Octet *received) {
    uint32_t idle, levels;
    uint16_t tx=(uint16_t)((uint16_t)address<<8 | data);
    unsigned rx=0;
    /* Even one incorrect preflight after native handoff invalidates
     * ownership, including between FIFO staging and transmission. */
    if ((PioGetDirs() & (outputs|miso))!=outputs) goto unavailable;
    idle=PioGets() & outputs;
    if ((idle & (nss|sck))!=nss) goto unavailable;

    /* Fixed length, two octets under one select. Do not mask interrupts
     * or call a native service until the slave is deselected again. */
    PioSets(nss,0);
    for (unsigned bit=0;bit<16;++bit) {
        uint32_t d=(tx & 0x8000u) ? mosi : 0;
        PioSets(mosi,d);
        if ((PioGets() & outputs)!=d) goto failed;
        PioSets(sck,sck);
        levels=PioGets();
        if ((levels & outputs)!=(d|sck)) goto failed;
        if (bit>=8) rx=rx*2u+((levels&miso) ? 1u : 0u);
        PioSets(sck,0);
        if ((PioGets() & outputs)!=d) goto failed;
        tx=(uint16_t)(tx<<1);
    }
    PioSets(nss,nss);
    PioSets(mosi,idle & mosi);
    if ((PioGets() & outputs)!=idle) goto failed;
    *received=(Octet)rx;
    return true;

failed:
    /* The last bit may already have been clocked. Deselect and restore
     * idle once, then forbid any further register traffic this boot. */
    PioSets(nss,nss);
    PioSets(sck|mosi,idle & mosi);
unavailable:
    slrc610_bus_lost();
    return false;
}

/* Keep the PR03 EEPROM supply, button, reader control lines and
 * five native antenna enables out of the optional SPI transport. */
static bool available_pin(unsigned pin) {
    return pin<32 && pin!=2 && pin!=15 && pin!=18 && (pin<20 || pin>25);
}

bool golden_csr_pio_attach(const GoldenSpiPins *p,
                           bool (*ready)(uint32_t *,unsigned *,unsigned *)) {
    SlrcBus bus={pio_transfer,NULL,ready};
    if (!p || !available_pin(p->nss) || !available_pin(p->sck) ||
        !available_pin(p->mosi) || !available_pin(p->miso) ||
        p->nss==p->sck || p->nss==p->mosi || p->nss==p->miso ||
        p->sck==p->mosi || p->sck==p->miso || p->mosi==p->miso ||
        !slrc610_attach(&bus)) return false;
    nss=UINT32_C(1)<<p->nss;
    sck=UINT32_C(1)<<p->sck;
    mosi=UINT32_C(1)<<p->mosi;
    miso=UINT32_C(1)<<p->miso;
    outputs=nss|sck|mosi;
    return true;
}
