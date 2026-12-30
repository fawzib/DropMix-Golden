/* Behavioral reconstruction for the offline PR03 equivalence test only.
 * Names are local. On this target unsigned and pointers are 16-bit words.
 * No controller entry point, memory image, loader or hardware access here.
 */
typedef unsigned word;
extern word boot_state[], scan_context[], scan_buffer[], *active_buffer;
extern word pins[], scratch[2], reg, irq;
extern void pin_mode(word pin, word mode);
extern void pin_direction(word pin, word output);
extern void pin_pull(word low, word high, word pull);
extern word descriptor(void);
typedef struct {
    word command, mask, reserved[8], timer, report;
} Scan;
extern void clear_counts(Scan *context);
extern void early_start(word *state);
extern void scan(word *context);
extern word get_pin(word pin);
extern void set_pin(word pin, word level);
extern word send(word *data, word length, word sync);
extern word receive(word *address, word *data, word length, word sync);

void AppPowerOnReset(void);
void scan_timer(word id);
word button_down(void);
void select_antenna(word slot);
void delay_ticks(word ticks);
word write_reg(word address, const word *value);
word read_reg(word address, word *value);
void field(word enabled);
void enable_bit(void);
void prepare_scan(void);
void clear_irq(void);
void enable_irq(void);
word reader_present(void);
word configure(void);
word reader_init(void);
void io_setup(void);
word wait_pin(word ticks);
void antenna_setup(void);
word reader_start(Scan *context);

void AppPowerOnReset(void)
{
    early_start(boot_state);
    active_buffer = scan_buffer;
}

void scan_timer(word id)
{
    scan(scan_context);
}

word button_down(void)
{
    return !get_pin(15);
}

void select_antenna(word slot)
{
    set_pin(21, 0);
    set_pin(22, 0);
    set_pin(23, 0);
    set_pin(24, 0);
    set_pin(25, 0);
    if (slot < 5)
        set_pin(pins[slot], 1);
}

void delay_ticks(word ticks)
{
    while (ticks) {
        __asm__ volatile ("nop\n\tnop\n\tnop\n\tnop\n\tnop\n\tnop\n\tnop\n\tnop");
        ticks--;
    }
}

word write_reg(word address, const word *value)
{
    scratch[0] = (address << 1) & 0xfe;
    scratch[1] = *value;
    return send(scratch, 2, 1);
}

word read_reg(word address, word *value)
{
    address = (address << 1) | 1;
    if (receive(&address, scratch, 2, 1) == 1) {
        *value = scratch[0];
        return 1;
    }
    return 0;
}

void field(word enabled)
{
    read_reg(0x28, &reg);
    if (enabled == 1)
        reg |= 8;
    else
        reg &= ~8u;
    write_reg(0x28, &reg);
}

void enable_bit(void)
{
    read_reg(2, &reg);
    reg |= 0x10;
    write_reg(2, &reg);
}

/* The original shares the staging word even across consecutive writes. */
#define STAGE(address, value) do { reg = (value); write_reg((address), &reg); } while (0)

void prepare_scan(void)
{
    STAGE(0x00, 0);
    STAGE(0x0c, 0x80);
    STAGE(0x2e, 14);
    STAGE(0x33, 1);
    STAGE(0x2d, 0xfb);
}

void clear_irq(void)
{
    irq = 0;
    STAGE(0x07, 0x7f);
    write_reg(6, &reg);
}

void enable_irq(void)
{
    STAGE(0x08, 4);
    STAGE(0x09, 0x40);
    clear_irq();
}

word reader_present(void)
{
    if (read_reg(0x7f, &reg) == 1) {
        if (reg == 0x18)
            return 1;
        return 0;
    }
    return 0;
}

word configure(void)
{
    STAGE(0x00, 31);
    delay_ticks(2000);
    STAGE(0x00, 0);
    STAGE(0x03, 0xf5);
    STAGE(0x0c, 0x80);
    STAGE(0x28, 0x8f);
    STAGE(0x29, 16);
    STAGE(0x2a, 1);
    STAGE(0x2c, 16);
    STAGE(0x2d, 0x90);
    STAGE(0x2e, 14);
    STAGE(0x2f, 0);
    STAGE(0x32, 0x18);
    STAGE(0x33, 1);
    STAGE(0x36, 0x8e);
    STAGE(0x37, 0x36);
    STAGE(0x3c, 0);
    enable_bit();
    STAGE(0x05, 7);
    write_reg(5, &reg);
    STAGE(0x00, 13);
    return 1;
}

word reader_init(void)
{
    io_setup();
    delay_ticks(2500);
    if (!reader_present())
        return 0xe108;
    configure();
    enable_irq();
    clear_irq();
    field(0);
    return 0;
}

void io_setup(void)
{
    word low, high;
    pin_mode(18, 0);
    high = 4;
    low = 0;
    pin_pull(low, high, 3);
    pin_direction(18, 0);
    pin_mode(20, 0);
    pin_direction(20, 1);
}

word wait_pin(word ticks)
{
    while (irq != 1 && ticks) {
        ticks--;
        irq = get_pin(18);
    }
    return !!ticks;
}

void antenna_setup(void)
{
    pin_mode(21, 0);
    pin_mode(22, 0);
    pin_mode(23, 0);
    pin_mode(24, 0);
    pin_mode(25, 0);
    pin_direction(21, 1);
    pin_direction(22, 1);
    pin_direction(23, 1);
    pin_direction(24, 1);
    pin_direction(25, 1);
    set_pin(21, 0);
    set_pin(22, 0);
    set_pin(23, 0);
    set_pin(24, 0);
    set_pin(25, 0);
}

word reader_start(Scan *context)
{
    word status = 0;
    antenna_setup();
    status = reader_init();
    if (status == 0) {
        context->timer = 0;
        context->command = 0xa2;
        context->mask = 0;
        context->report = descriptor();
        clear_counts(context);
        return 1;
    }
    return 0;
}
