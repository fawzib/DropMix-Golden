#include "../board.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>

static bool never_lookup(uint16_t id) {
    (void)id;
    assert(0 && "Discovery must not consult the game catalog");
    return false;
}

int main(int argc, char **argv)
{
    BoardIO platform={.known=never_lookup};
    BoardSlot scan[INV_SLOTS]={
        {{1,INV_V},0,0,0}, {{3,INV_A|INV_F|INV_B},0,0,0}, {{1,INV_A},4,8,4},
        {{1,INV_OTHER},0,0,0}, {{0,0},0,0,0}
    };
    InventorySlot s[INV_SLOTS];
    unsigned char packet[INV_LENGTH], previous[INV_LENGTH];
    FILE *f;
    assert(argc == 2);
    f = fopen(argv[1], "wb");
    assert(f);
    assert(board_init(&platform));
    assert(!board_observe(scan,1,2));
    assert(board_enable_nfc(10,true,true));
    assert(!board_read_report(packet,10,false));
    assert(board_read_report(packet,10,true));
    assert(packet[2]==0 && packet[3]==0 && packet[8]==INV_UNOBSERVED);
    assert(!board_observe(scan,10,11));
    assert(!board_observe(scan,12,11));
    assert(!board_observe(scan,11,3011));
    /* Use the actual firmware sequence counter across 16-bit rollover. */
    for (uint32_t i=1;i<=65535UL;++i) assert(board_observe(scan,i+4000,i+4001));
    assert(board_read_report(packet,69536,true));
    assert(packet[2]==255 && packet[3]==255 && packet[9]==(INV_A|INV_CLASSIC_PROFILE));
    assert(fwrite(packet, 1, INV_LENGTH, f) == INV_LENGTH);
    memcpy(previous,packet,sizeof(packet));
    assert(!board_observe(scan,69535,69536));
    assert(board_read_report(packet,69536,true) && !memcmp(packet,previous,sizeof(packet)));
    assert(board_observe(scan,69536,69537) && board_read_report(packet,69537,true));
    assert(packet[2]==0 && packet[3]==0);
    assert(fwrite(packet, 1, INV_LENGTH, f) == INV_LENGTH);
    for (unsigned i=0;i<INV_SLOTS;++i) s[i]=scan[i].tags;
    s[2].technologies |= INV_CLASSIC_PROFILE;
    memcpy(previous, packet, sizeof(packet));
    s[4].technologies = INV_A;
    assert(!inventory_report(1, s, packet));
    assert(!memcmp(previous, packet, sizeof(packet)));
    s[4].technologies = 0;
    s[4].count = 256;
    assert(!inventory_report(1, s, packet));
    s[4].count = 1;
    assert(!inventory_report(1, s, packet));
    s[4].technologies = INV_A|INV_V;
    assert(!inventory_report(1, s, packet));
    s[4].technologies = INV_B;
    s[2].count = 2;
    assert(!inventory_report(1, s, packet));
    s[2].count = 1;
    s[2].technologies = INV_CLASSIC_PROFILE|INV_V;
    assert(!inventory_report(1, s, packet));
    s[0].count = INV_COLLISION; s[0].technologies = 0;
    s[1].count = INV_ERROR; s[1].technologies = 0;
    s[2].count = INV_UNOBSERVED; s[2].technologies = 0;
    s[3].technologies = INV_A;
    for (unsigned i=0;i<INV_SLOTS;++i) scan[i]=(BoardSlot){.tags=s[i]};
    assert(board_observe(scan,69537,69538) && board_read_report(packet,69538,true));
    assert(fwrite(packet, 1, INV_LENGTH, f) == INV_LENGTH);
    assert(board_read_report(packet,72537,true) && packet[4]==INV_UNOBSERVED);
    for (unsigned i=0; i<INV_SLOTS; ++i) scan[i]=(BoardSlot){{1,INV_A},4,8,4};
    assert(board_observe(scan,72538,72539) && board_read_report(packet,72539,true));
    for (unsigned i=0; i<INV_SLOTS; ++i) assert(packet[5+2*i]==(INV_A|INV_CLASSIC_PROFILE));
    scan[0].tags.technologies|=INV_CLASSIC_PROFILE;
    assert(!board_observe(scan,72539,72540));
    assert(board_read_report(packet,72540,true) && packet[4]==INV_UNOBSERVED);
    scan[0].tags.technologies=INV_A;
    scan[0].final_sak=4;
    scan[1].final_sak=0x108;
    assert(board_observe(scan,72541,72542) && board_read_report(packet,72542,true));
    assert(packet[4]==INV_COLLISION && packet[6]==INV_ERROR);
    board_disconnected(72543);
    assert(!board_read_report(packet,72544,true));
    assert(board_enable_nfc(UINT32_MAX-5,true,true));
    assert(board_read_report(packet,UINT32_MAX-4,true) && packet[4]==INV_UNOBSERVED);
    assert(!board_observe(scan,UINT32_MAX-6,1));
    assert(board_observe(scan,UINT32_MAX-1,2) && board_read_report(packet,2,true));
    assert(packet[4]==INV_COLLISION && packet[6]==INV_ERROR);
    scan[0]=(BoardSlot){{1,INV_MODE3},0,0,0};
    scan[1]=(BoardSlot){{1,INV_EPC_UID},0,0,0};
    scan[2]=(BoardSlot){{3,INV_MODE3|INV_EPC_UID|INV_V},0,0,0};
    assert(board_observe(scan,3,4) && board_read_report(packet,4,true));
    assert(packet[1]==2 && fwrite(packet,1,INV_LENGTH,f)==INV_LENGTH);
    assert(fclose(f)==0);
    scan[2].tags.count=2;
    assert(!board_observe(scan,5,6));
    puts("Integrated report: all five slots, 65536 scans through wrap, stale and missing scans, disconnect and clock wrap passed.");
    return 0;
}
