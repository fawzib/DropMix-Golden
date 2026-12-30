#include "adv_callbacks.h"

word prepare_advertisement(word passthrough, word reserved, volatile AdvWindow frame)
{
    volatile word *resume = (volatile word *)((word)&frame - 1);
    word state[2], bytes[3];
    AdvAddress *address;
    word channel, primary, secondary;
    word *buffer;
    if (!port_active)
        return passthrough;
    if (rom____libgatt_lib_db_4015(2) != 2) {
        *resume = 0xcee3;
        return 12;
    }

    channel = frame.channel;
    primary = frame.primary;
    secondary = frame.secondary;
    address = frame.address;
    advert_type = 65;
    advert_primary = primary;
    rom____libgatt_lib_db_3944(state);
    buffer = rom____libgatt_lib_db_3947(advert_queue);
    advert_secondary = secondary;
    __builtin_memcpy(&advert_address, address, sizeof *address);
    rom____libgatt_lib_db_4023(address, bytes);
    rom____libgatt_lib_db_3925(buffer + 8, bytes, 6);
    buffer[1] = 12;
    buffer[0] = (primary << 6) | (secondary << 7) | 1;
    rom____libgatt_lib_db_3945(state);
    advert_channel = channel;
    advert_control &= ~2u;
    return *resume = 0xceda;
}
