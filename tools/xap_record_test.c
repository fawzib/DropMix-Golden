/* Android vectors -> isolated application adapter -> synthetic scan entries. */
#include "firmware/board.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>

static void refuse(Field tag,const Octet *message,unsigned length) {
    Octet id[10];
    memset(id,0xaa,sizeof id);
    assert(!board_decode_record(&tag,message,length,id));
    for (unsigned k=0;k<sizeof id;k++) assert(id[k]==0xaa);
}

int main(int argc,char **argv) {
    assert(argc==3 || argc==4);
    FILE *decoded=argc==4 ? fopen(argv[3],"wb") : NULL;
    assert(argc==3 || decoded);
    FILE *vectors=fopen(argv[1],"rb"), *game=fopen(argv[2],"rb");
    assert(vectors && game);
    for (unsigned i=0;i<440;i++) {
        Octet v[318],printed[2],ndef[10]={0xaa,0},compact[10]={0xaa,1};
        assert(fread(v,1,sizeof v,vectors)==sizeof v);
        assert(fread(printed,1,2,game)==2 && !memcmp(v,printed,2));
        Field tag={NDEF_TYPE5,{1,2,3,4,5,6,2,0xe0},45,false,8};
        assert(board_decode_record(&tag,v+8,45,ndef));
        refuse(tag,v+8,44);
        tag.capacity=44;
        refuse(tag,v+8,45);
        tag.capacity=64;
        tag.kind=ORIGINAL;
        refuse(tag,v+8,45);
        refuse(tag,v+41,12);
        tag.kind=OTHER;
        refuse(tag,v+41,12);
        tag.kind=NDEF_TYPE2;
        refuse(tag,v+8,45);
        tag.kind=DEDICATED_V;
        assert(board_decode_record(&tag,v+41,12,compact));
        assert(ndef[0]==0xaa && !ndef[1] && compact[0]==0xaa && compact[1]==1);
        assert(!memcmp(printed,compact+2,2) && !memcmp(ndef+2,compact+2,8));
        if (decoded) {
            assert(fwrite(ndef,1,10,decoded)==10);
            assert(fwrite(compact,1,10,decoded)==10);
        }
        refuse(tag,v+41,11);
        v[41]^=1;
        refuse(tag,v+41,12);
        tag.kind=NDEF_TYPE5;
        refuse(tag,v+8,45);
        v[41]^=1;
        tag.uid_length=7;
        refuse(tag,v+8,45);
        tag.uid_length=8;
        tag.uid[0]^=1;
        Octet second[10]={0x63,0x29};
        assert(board_decode_record(&tag,v+8,45,second));
        assert(!memcmp(printed,second+2,2) && memcmp(ndef+2,second+2,8));
        /* The independent report fixture supplies native order. The decoder
         * receives no slot, stack information or original record. */
        for (unsigned slot=0;slot<SLOTS;slot++) {
            for (unsigned order=0;order<4;order++) {
                Octet report[GAME_SUMMARY_BYTES+4+2*GAME_DETAIL_BYTES];
                assert(fread(report,1,sizeof report,game)==sizeof report);
                if (order==3) continue; /* original alone */
                unsigned at=GAME_SUMMARY_BYTES+4+2+(order==1?GAME_DETAIL_BYTES:0);
                assert(!memcmp(ndef+2,report+at,8));
            }
        }
    }
    assert(fgetc(game)==EOF && fgetc(vectors)==EOF);
    assert(!fclose(game) && !fclose(vectors));
    if (decoded) assert(!fclose(decoded));
    puts("Playback adapter passed 440 IDs, two formats, 6600 game comparisons and rejected inputs.");
    return 0;
}
