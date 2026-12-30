#include "platform.h"

void reset_pending(void)
{
    if (system_timer) {
        void (*cancel)(word) = (void (*)(word))(timer_offset + 0xe019u);
        cancel(system_timer);
        system_timer = 0;
    }
}

word store_advertising(word length, word *data, word is_scan)
{
    word status = rom_LsStoreAdvScanData_A05(length, data, is_scan);
    if (!status) {
        if (!is_scan)
            application_state = 1;
        status = refresh_advertising();
    }
    return status;
}

word port_ready(word port)
{
    word saved[3], ready;
    save_settings(saved);
    setting_a = 7;
    setting_b = 70;
    setting_c = port << 3;
    ready = (latch_a & 64) || !(latch_b & 255);
    apply_settings(saved);
    return ready;
}

word active_port_ready(void)
{
    return port_ready(selected_port);
}

void write_port(word address, word value, word mask)
{
    do {
        while (!active_port_ready()) { }
        rom____libgatt_lib_db_4122(address, value, mask);
    } while (!active_port_ready());
}

dword read_long_port(word address)
{
    dword value;
    do {
        while (!active_port_ready()) { }
        value = rom____libgatt_lib_db_4120(address);
    } while (!active_port_ready());
    return value;
}

word read_port(word address)
{
    word value;
    do {
        while (!active_port_ready()) { }
        value = rom____libgatt_lib_db_4119(address);
    } while (!active_port_ready());
    return value;
}

void wait_port(word port)
{
    while (!port_ready(port)) { }
}

void radio_defaults(void)
{
    if (conflict_flag)
        radio_control = (radio_control & 0xff00) | 0xbf;
    else {
        radio_start = 0;
        radio_end = 0x3ff;
    }
    radio_buffer_b = radio_buffer_a = 0x200;
    radio_mode = 0;
}

void ram_app_init(void)
{
    rom_memset(first_bss, 0, 0x8d7);
    rom____libgatt_lib_db_4323(on_reset);
    rom____libgatt_lib_db_4322(on_init);
    rom____libgatt_lib_db_4324(on_system);
    rom____libgatt_lib_db_4366(configure_core);
    if (rom_IdGetRomBuild() != 507)
        rom_fault(29);
    rom____libgatt_lib_db_4492(build_number);
    rom_installAppProcessLmEvent(on_link);
}

void peripheral_start(void)
{
    rom____libgatt_lib_db_4276();
    trigger_line = 1;
    wait_cycle();
    trigger_line = 0;
    rom____libgatt_lib_db_4283();
}

word nvm_install(void)
{
    word status = rom_NvmConfigureI2cEeprom_A05();
    nvm_reopen = close_i2c;
    nvm_open = (Callback)nvm_install;
    nvm_read_callback = (Callback)read_nvm;
    nvm_write_callback = (Callback)write_nvm;
    nvm_fill_callback = (Callback)fill_nvm;
    return status;
}

word configure_pwm(word channel, word mode_id, word a, word b, word c, word d, word e, word f, word g)
{
    word saved = pwm_mode;
    if (!rom_PioConfigPWM_A05(channel, mode_id, a, b, c, d, e, f, g))
        return 0;
    pwm_mode = (saved & ~(3u << (channel * 2))) | (mode_id << (channel * 2));
    return 1;
}

void refresh_signal(void)
{
    switch (signal_state[0]) {
    case 0:
        if (active_channel) {
            rom____libgatt_lib_db_4178();
            rom____libgatt_lib_db_4443(0);
            active_channel = 0;
        }
        break;
    case 1:
        if (!active_channel) {
            rom____libgatt_lib_db_4443(1);
            active_channel = 1;
            rom____libgatt_lib_db_4181();
        }
        rom____libgatt_lib_db_4180(2 * signal_state[1]);
        if (signal_state[3]) {
            signal_control = 1;
            signal_options |= 1;
            signal_options &= 0xbfff;
            signal_period = signal_state[3];
        } else {
            signal_options &= 0xfffe;
            signal_control = 0;
        }
        signal_low = 0xfcff;
        signal_high = 0x7f00;
        break;
    }
}

void register_link_callbacks(void)
{
    rom____libgatt_lib_db_3959(filter_event, filter_data);
}

void reset_peripherals(void)
{
    register_gate = 0x137b;
    reset_flags |= 4;
    register_gate = 0;
}
