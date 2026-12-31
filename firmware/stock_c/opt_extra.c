#include "extra.h"

void initialize_stack(void)
{
    rom____libgatt_lib_db_74();
    rom_l2cap_init();
    rom____libgatt_lib_db_465();
    init_link_state();
    connection_config = 0x607;
    rom____libgatt_lib_db_139();
    rom_memset(stack_area.entries, 0, sizeof(stack_area.entries));
    stack_area.entries[0].marker = 0xffff;
    stack_area.entries[1].marker = stack_area.entries[0].marker;
    register_link_callbacks();
}

void set_storage_power(word active)
{
    if (storage_supply.enabled) {
        if (active == 0)
            rom_PioSet(storage_supply.pin, storage_supply.standby);
        else
            rom_PioSet(storage_supply.pin, !storage_supply.standby);
    }
}

void setup_storage(word enable, word level, word pin)
{
    void (*const i2c_enable)(word) = (void (*)(word))&i2c_enable_entry;
    void (*const init_bus)(word, word, word, word) =
        (void (*)(word, word, word, word))&i2c_init_entry;
    void (*const set_clock)(word, word) = (void (*)(word, word))&i2c_clock_entry;
    void (*const set_mode)(word, word) = (void (*)(word, word))&pin_mode_entry;
    void (*const set_direction)(word, word) = (void (*)(word, word))&pin_direction_entry;

    i2c_enable(0);
    init_bus(255, 255, 2, 7);
    set_clock(15, 21);
    i2c_enable(1);
    storage_supply.enabled = enable;
    if (enable) {
        storage_supply.pin = pin & 31;
        storage_supply.standby = level;
        set_mode(storage_supply.pin, 0);
        set_direction(storage_supply.pin, 1);
        set_storage_power(0);
    }
}

void exchange_values(word a, word b, word c, word d)
{
    Callback begin = (Callback)&transfer_enter_entry;
    begin();
    transfer_data[0] = a;
    transfer_data[1] = b;
    transfer_data[2] = c;
    transfer_data[3] = d;
    transfer_active = 1;
    /* PR03 samples the completion flag twice on each iteration. */
    while (!(transfer_done | transfer_done)) { }
    transfer_active = 0;
    rom____libgatt_lib_db_4283();
}
