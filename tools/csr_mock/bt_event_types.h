#ifndef GOLDEN_TEST_BT_EVENT_H
#define GOLDEN_TEST_BT_EVENT_H
#include <gatt.h>
/* A05 event numbers, cross-checked with the SDK by xap_objects.py. */
typedef enum { LM_EV_DISCONNECT_COMPLETE=5, LM_EV_CONNECTION_COMPLETE=0x3e,
               GATT_ADD_DB_CFM=0xa80, GATT_CONNECT_CFM=0xa82, SM_SIMPLE_PAIRING_COMPLETE_IND=0xac0,
               GATT_ACCESS_IND=0x0a9c, GATT_DISCONNECT_IND=0x0a86,
               GATT_DISCONNECT_CFM=0x0a85 } lm_event_code;
typedef struct { lm_event_code event_code; } LM_EVENT_COMMON_T;
typedef struct {
    LM_EVENT_COMMON_T event;
    uint16 cid,handle,flags,offset,size_value;
    uint8 *value;
} GATT_ACCESS_IND_T;
/* Opaque address words preserve the offsets used by the connection checks. */
typedef struct { uint16 words[4]; } BD_ADDR_T;
typedef struct { uint16 type; BD_ADDR_T addr; } TYPED_BD_ADDR_T;
typedef struct { LM_EVENT_COMMON_T event; sys_status result; } GATT_ADD_DB_CFM_T;
typedef struct {
    LM_EVENT_COMMON_T event;
    TYPED_BD_ADDR_T bd_addr;
    uint16 cid;
    sys_status result;
} GATT_CONNECT_CFM_T;
typedef struct {
    LM_EVENT_COMMON_T event;
    TYPED_BD_ADDR_T bd_addr;
    sys_status status;
} SM_SIMPLE_PAIRING_COMPLETE_IND_T;
typedef union {
    LM_EVENT_COMMON_T event;
    GATT_ACCESS_IND_T prim_access_ind;
    GATT_ADD_DB_CFM_T prim_add_db_cfm;
    GATT_CONNECT_CFM_T prim_connect_cfm;
    SM_SIMPLE_PAIRING_COMPLETE_IND_T sm_simple_pairing_complete_ind;
    struct { LM_EVENT_COMMON_T event;
             struct {
                 uint16 status,connection_handle,role,peer_address_type;
                 BD_ADDR_T peer_address;
                 uint16 conn_interval,conn_latency,supervision_timeout;
             } data;
    } connection_complete;
    struct { LM_EVENT_COMMON_T event; struct { uint16 status,handle,reason; } data; } disconnect_complete;
    struct { LM_EVENT_COMMON_T event; uint16 cid; sys_status reason; } prim_disconnect_ind;
    struct { LM_EVENT_COMMON_T event; uint16 cid; sys_status result; } prim_disconnect_cfm;
} LM_EVENT_T;
#endif
