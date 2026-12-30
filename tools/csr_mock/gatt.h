/* Test subset of the CSR service interface. Never install in an SDK. */
#ifndef GOLDEN_TEST_GATT_H
#define GOLDEN_TEST_GATT_H
/* The CSR101x macros header reserves this name. */
#define OFF (0)
#define NORMAL (1)
typedef unsigned char uint8;
typedef unsigned short uint16;
typedef enum { sys_status_success=0, gatt_status_read_not_permitted=0x0a02,
               gatt_status_write_not_permitted=0x0a03 } sys_status;
#define ATT_ACCESS_READ 1
#define ATT_ACCESS_WRITE 2
#define ATT_ACCESS_PERMISSION 0x8000u
#define ATT_ACCESS_WRITE_COMPLETE 0x4000u
void GattAccessRsp(uint16, uint16, sys_status, uint16, uint8 *);
#endif
