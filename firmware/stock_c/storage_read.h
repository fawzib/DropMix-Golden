#ifndef PR03_STORAGE_READ_H
#define PR03_STORAGE_READ_H
#include "support.h"

/* Alias for storage_read in support.h. On XAP the low and high halves
 * of the address occupy the same argument registers as address and bank. */
word read_block(unsigned long address, word bytes, word *destination); /* 3246 */
word crc_words(const word *words, word count); /* 31ee */

#endif
