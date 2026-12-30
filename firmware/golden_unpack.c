/* Experimental storage budget test for Golden code only. Runs in the
 * offline XAP replay, never calls the output or any device routine.
 * Caller supplies n words, with the input right-aligned, two checksums,
 * 128 class words and 1664 separate zeroed adaptive counters. */
#include <stdint.h>
#include <stdbool.h>

bool golden_unpack(uint16_t *buf, uint16_t n, uint16_t size, const uint16_t *work,
                   uint16_t *counts);

bool golden_unpack(uint16_t *buf, uint16_t n, uint16_t size, const uint16_t *work,
                   uint16_t *counts) {
    if (!size || size>n) return false;
    uint16_t *src=buf+(n-size), *end=buf+n;
    uint16_t bits=*src++, left=1, offset=bits>>1, span=0x8000u;
    uint16_t op=0, a=0, b=0;
    while (buf!=end) {
        uint16_t result=0;
        for (unsigned half=0;half<2;++half) {
            /* Previous opcode predicts opcode, current opcode predicts operand. */
            uint16_t pair=work[2+(op>>1)];
            if (op&1) pair>>=8;
            unsigned context=half ? (pair&15) : ((pair>>4)&7);
            if (half ? (context<7 || context>=11) : context==7) return false;
            unsigned node=1;
            do {
                /* Only the final bit shares a bank across contexts. */
                unsigned base=(node<128 ? context : 10+half)*128;
                uint16_t *p=counts+base+node;
                unsigned z=*p>>8, total=2*(z+(*p&255)+1);
                uint32_t product=(uint32_t)(span-2)*(2*z+1);
#ifdef CSR101x
                /* XAP has a 32/16 divide. The ratio is strictly below
                 * one, so the quotient always fits AL. AH gets the remainder. */
                __asm__("udiv\t%f1" : "+d"(product) : "m"(total));
#else
                product/=total;
#endif
                uint16_t cut=1+(uint16_t)product;
                node*=2;
                if (offset>=cut) {
                    ++node;
                    offset-=cut;
                    span-=cut;
                    ++*p;
                } else {
                    span=cut;
                    *p+=256;
                }
                if (*p&0x8080u) *p=(*p>>1)&0x7f7fu;
                while (span<0x8000u) {
                    if (!left) {
                        if (src==end) return false;
                        bits=*src++;
                        left=16;
                    }
                    --left;
                    offset=(offset<<1)|((bits>>left)&1);
                    span<<=1;
                }
            } while (node<256);
            if (!half) op=node&255;
            else result=op|((node&255u)<<8);
        }
        /* Never overwrite a word before fetching all its bits. */
        if (buf>=src) return false;
        a+=result;
        b+=a;
        *buf++=result;
    }
    return src==end && !offset && !(bits&((1u<<left)-1)) && a==work[0] && b==work[1];
}
