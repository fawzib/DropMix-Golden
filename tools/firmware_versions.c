/* DropMix 1.9.0 Android, both ABIs. Compare only the two version strings.
 * The game continues to supply the image, connection and prompt checks. */
typedef __UINTPTR_TYPE__ Addr;
typedef unsigned int U;
typedef struct { Addr type, monitor; int length; unsigned short value[]; } String;

/* Static IL2CPP method. Only the last two arguments carry values.
 * Keep PR's variable-width decimal numbers and case-insensitive ASCII.
 * Compare the family first so stock PR03 never replaces DG01 automatically. */
int firmware_newer(void *unused, const String *current, const String *latest) {
    U old_family = 0, old_number = 0;
    for (U i = 0; i < 2; i++) {
        const String *s = i ? latest : current;
        if (!s || s->length < 17) return 0;
        const unsigned short *p = s->value;
        if ((p[0] | 32) != 'c' || p[1] != '3' || p[2] != '4' || p[3] != '1' ||
            p[4] != '0' || p[5] != '_' || (p[6] | 32) != 'c' || (p[7] | 32) != 's' ||
            (p[8] | 32) != 'r' || p[9] != '_' || (p[10] | 32) != 'g' ||
            (p[11] | 32) != 't' || (p[12] | 32) != 'r' || p[13] != '_') return 0;
        U dg = (p[14] | 32) == 'd' && (p[15] | 32) == 'g';
        if (dg ? s->length != 18 : (p[14] | 32) != 'p' || (p[15] | 32) != 'r') return 0;
        U number = 0;
        for (int j = 16; j < s->length; j++) {
            U digit = (U)p[j] - '0';
            if (digit > 9 || number > 214748364 || (number == 214748364 && digit > 7))
                return 0;
            number = number * 10 + digit;
        }
        if (i) return dg == old_family ? number > old_number : dg;
        old_family = dg;
        old_number = number;
    }
    return 0;
}
