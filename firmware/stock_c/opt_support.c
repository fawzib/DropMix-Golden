#include "support.h"

void remember_fields(word a, word b, word c, word d)
{
    saved_0 = a;
    saved_1 = b;
    saved_2 = c;
    saved_3 = d;
}

void reset_system(void)
{
    rom_WarmReset();
}

word read_checked(word address, word *value)
{
    word pair, status;
    *value = 0;
    status = storage_read(address, 0, 2, &pair);
    if (!status && (pair & 0xff00) == ((~pair) << 8))
        *value = pair & 255;
    return status;
}

word load_version(word *version)
{
    return read_checked(shared_base + 128, version);
}

word load_app(word *application)
{
    return read_checked(shared_base, application);
}

word read_legacy(word *record)
{
    return storage_read(shared_base, 0, 78, record);
}

word current_app(void)
{
    word version, application, legacy[39];
    setup_storage(0, 0, 0);
    if (!shared_base && find_settings())
        return 255;
    if (load_version(&version))
        return 255;
    if (!version) {
        if (read_legacy(legacy))
            return 255;
        return legacy[2];
    }
    if (load_app(&application))
        return 255;
    return application;
}

word storage_ready(word a, word b)
{
    return 0;
}

word storage_write(word address, word bank, word size, word *data)
{
    word result;
    set_storage_power(1);
    result = rom_I2cEepromWrite(0x50, address, 1, size, data);
    set_storage_power(0);
    return result;
}

word storage_read(word address, word bank, word size, word *data)
{
    return rom_I2cEepromRead(0x50, address, 1, size, data);
}

word power_level(word *result)
{
    *result = get_power_level();
    return 0;
}

word set_advertising(word start, word type, word filter)
{
    reset_pending();
    return rom_LsStartStopAdvertise_A05(start, type, filter);
}

void cancel_connect(void)
{
    reset_pending();
    rom_GattCancelConnectReq_A05();
}

void save_settings(word *values)
{
    values[0] = setting_a;
    values[1] = setting_b;
    values[2] = setting_c;
}

void apply_settings(word *values)
{
    setting_a = values[0];
    setting_b = values[1];
    setting_c = values[2];
}

word get_power_level(void)
{
    return power_profile[4];
}

void setup_trim(void)
{
    trim_a = 0x1cd0;
    trim_b = 0x3c0a;
}

void configure_core(void)
{
    core_0 = 17;
    core_1 = 0x51d7;
}

void peripheral_enable(void)
{
    peripheral_run = 1;
}

void peripheral_disable(void)
{
    peripheral_run = 0;
}

void set_peripheral_mode(word state)
{
    if (state)
        peripheral_control |= 8;
    else
        peripheral_control &= ~8u;
}

word write_nvm(word *data, word count, word index)
{
    return rom_I2cEepromWrite(write_address, nvm_start + 2 * index, 1, 2 * count, data);
}

word fill_nvm(void)
{
    word remaining = nvm_words;
    word status = 0, chunk = 16, index = 0;
    rom_memset(fill_buffer, 0xffff, 16);
    while (remaining && !status) {
        if (chunk > remaining)
            chunk = remaining;
        status = write_nvm(fill_buffer, chunk, index);
        remaining -= chunk;
        index += chunk;
    }
    return status;
}

word read_nvm(word *data, word count, word index)
{
    return rom_I2cEepromRead(write_address, nvm_start + 2 * index, 1, 2 * count, data);
}

void close_i2c(void)
{
    rom_I2cEnable(0);
    rom_PioSetI2CPullMode(i2c_pull);
}

void pin_mode(word pin, word mode_id)
{
    switch (mode_id) {
    case 8: mode_id = 9; break;
    case 9: mode_id = 11; break;
    }
    rom_PioSetMode_A05(pin, mode_id);
}

word get_interface_revision(void)
{
    return interface_revision;
}

void program_signal(word ticks)
{
    signal_state[0] = 1;
    signal_state[1] = ticks;
    signal_state[3] = 0;
    refresh_signal();
}

void start_signal(word level)
{
    if (level < 40)
        program_signal((level + 1201) * 2);
}

void stop_signal(void)
{
    signal_state[0] = 0;
    refresh_signal();
}

word sample_input(word channel)
{
    word minimum, maximum, sum, left, sample;
    sum = rom____libgatt_lib_db_4519(channel);
    minimum = sum;
    maximum = sum;
    left = 5;
    while (left--) {
        sample = rom____libgatt_lib_db_4519(channel);
        sum += sample;
        if (sample > maximum)
            maximum = sample;
        if (sample < minimum)
            minimum = sample;
    }
    return (sum - minimum - maximum) / 4;
}
