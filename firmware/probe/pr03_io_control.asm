; Reconstructed MCS-51 sources for the two independent PR03 programs.
; Both assemble from byte zero. Labels are local to each section.
; Numbers are hexadecimal. Bit addresses and direct byte addresses are distinct.
; The XAP lengths, packing and offsets are handled by tools/pr03_io_control.py.

.section aux

; The first program polls nine flags and acknowledges each selected branch.
; Names describe observed operations. The MOVX peripheral map is unverified.
entry:
    mov 0x7f, #0x00
poll_c7:
    jnb 0xc7, poll_d8
    ajmp service_c7
ack_c7:
    setb 0xcf
    clr 0xc8
poll_d8:
    jnb 0xd8, poll_dc
    ajmp clear_bit4
ack_d8:
    setb 0xe8
    clr 0xe8
poll_dc:
    jnb 0xdc, poll_de
    ajmp dispatch_138
ack_dc:
    setb 0xec
    clr 0xe8
poll_de:
    jnb 0xde, poll_c0
    ajmp service_de
ack_de:
    setb 0xee
    clr 0xe8
poll_c0:
    jnb 0xc0, poll_c1
    ajmp compare_counters
ack_c0:
    setb 0xc8
    clr 0xc8
poll_c1:
    jnb 0xc1, poll_c2
    ajmp save_pair
ack_c1:
    setb 0xc9
    clr 0xc8
poll_c2:
    jnb 0xc2, poll_c4
    ajmp adjust_pair
ack_c2:
    setb 0xca
    clr 0xc8
poll_c4:
    jnb 0xc4, poll_c6
    ajmp compare_pair_80
ack_c4:
    setb 0xcc
    clr 0xc8
poll_c6:
    jnb 0xc6, poll_c7
    ajmp service_c6
ack_c6:
    setb 0xce
    clr 0xc8
    sjmp poll_c7

; D8 path. Clear bit 4 in the value read at 0138 and write the result twice.
clear_bit4:
    mov dptr, #0x0138
    movx a, @dptr
    clr 0xe4
    movx @dptr, a
    mov dptr, #0x013f
    movx @dptr, a
    ajmp ack_d8

; DC path. For four states and a zero pair, adjust the value at 0258.
dispatch_138:
    mov dptr, #0x0138
    movx a, @dptr
    cjne a, #0xc2, check_c3
    sjmp update_218
check_c3:
    cjne a, #0xc3, check_c4
    sjmp update_218
check_c4:
    cjne a, #0xc4, check_c6
    sjmp update_218
check_c6:
    cjne a, #0xc6, done_dc
update_218:
    mov dptr, #0x00e8
    movx a, @dptr
    jnz done_dc
    inc dptr
    movx a, @dptr
    jnz done_dc
    mov dptr, #0x0060
    movx a, @dptr
    jz use_offset
    add a, #0x02
use_offset:
    mov r0, a
    mov dptr, #0x0258
    movx a, @dptr
    add a, r0
    mov dptr, #0x0218
    movx @dptr, a
    mov dptr, #0x021f
    movx @dptr, a
done_dc:
    ajmp ack_dc

; C2 path. Restore R2 and R3 or correct the pair at 01D8.
adjust_pair:
    mov dptr, #0x00e8
    movx a, @dptr
    cjne a, #0x06, compare_pair
    mov dptr, #0x0200
    mov a, r2
    movx @dptr, a
    inc dptr
    mov a, r3
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    inc dptr
    movx @dptr, a
    sjmp done_c2
compare_pair:
    mov dptr, #0x0200
    movx a, @dptr
    mov r0, a
    clr c
    subb a, r2
    jnz correct_pair
    inc dptr
    movx a, @dptr
    mov r1, a
    subb a, r3
    jz done_c2
correct_pair:
    mov dptr, #0x01d8
    movx a, @dptr
    clr c
    subb a, r2
    mov r4, a
    inc dptr
    movx a, @dptr
    subb a, r3
    mov r5, a
    mov a, r4
    add a, r0
    mov dptr, #0x01d8
    movx @dptr, a
    mov a, r5
    addc a, r1
    inc dptr
    movx @dptr, a
    mov dptr, #0x01df
    movx @dptr, a
done_c2:
    ajmp ack_c2

; C1 path. Capture the pair at 0200 and conditionally update a wider counter.
save_pair:
    mov dptr, #0x01f0
    movx a, @dptr
    jnb 0xe0, save_200
    mov dptr, #0x01d8
    movx a, @dptr
    mov r0, a
    mov dptr, #0x0170
    movx a, @dptr
    clr c
    subb a, r0
    jnz save_200
    mov dptr, #0x01d9
    movx a, @dptr
    mov r0, a
    mov dptr, #0x0171
    movx a, @dptr
    clr c
    subb a, r0
    jnz save_200
    mov dptr, #0x02f8
    movx a, @dptr
    anl a, #0x01
    movx @dptr, a
    mov dptr, #0x02ff
    movx @dptr, a
save_200:
    mov dptr, #0x00e8
    movx a, @dptr
    mov r0, a
    mov dptr, #0x0200
    movx a, @dptr
    mov r2, a
    cjne r0, #0x06, save_high
    mov a, #0x02
    movx @dptr, a
save_high:
    inc dptr
    movx a, @dptr
    mov r3, a
    cjne r0, #0x06, inspect_flags
    mov a, #0x00
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    inc dptr
    movx @dptr, a
inspect_flags:
    mov dptr, #0x01f0
    movx a, @dptr
    jnb 0xe1, done_c1
    setb 0xd3
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    anl a, #0x0b
    movx @dptr, a
    mov dptr, #0x01f7
    movx @dptr, a

; In the alternate register bank form a signed delta from the three input bytes.
    mov dptr, #0x02c0
    movx a, @dptr
    mov r0, a
    inc dptr
    movx a, @dptr
    mov r1, a
    inc dptr
    movx a, @dptr
    jnb 0xe6, positive_delta
    setb 0xe7
    mov r2, a
    mov r3, #0xff
    sjmp clear_delta
positive_delta:
    clr 0xe7
    mov r2, a
    mov r3, #0x00
clear_delta:
    mov dptr, #0x02c0
    clr a
    movx @dptr, a
    inc dptr
    movx @dptr, a
    inc dptr
    movx @dptr, a
    inc dptr
    movx @dptr, a
    inc dptr
    movx @dptr, a
    inc dptr
    inc dptr
    movx @dptr, a

; Propagate the subtraction and borrow across six bytes.
    clr c
    mov dptr, #0x01c0
    movx a, @dptr
    subb a, r0
    movx @dptr, a
    inc dptr
    movx a, @dptr
    subb a, r1
    movx @dptr, a
    inc dptr
    movx a, @dptr
    subb a, r2
    movx @dptr, a
    inc dptr
    movx a, @dptr
    subb a, r3
    movx @dptr, a
    inc dptr
    movx a, @dptr
    subb a, r3
    movx @dptr, a
    inc dptr
    movx a, @dptr
    subb a, r3
    movx @dptr, a
    inc dptr
    movx @dptr, a
    clr 0xd3
done_c1:
    ajmp ack_c1

; C0 path. Compare two pairs before testing state CA.
compare_counters:
    mov dptr, #0x01d8
    movx a, @dptr
    mov r0, a
    mov dptr, #0x0170
    movx a, @dptr
    clr c
    subb a, r0
    jnz inspect_state
    mov dptr, #0x01d9
    movx a, @dptr
    mov r0, a
    mov dptr, #0x0171
    movx a, @dptr
    clr c
    subb a, r0
    jnz inspect_state
    mov dptr, #0x01a0
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    mov dptr, #0x022f
    movx @dptr, a
inspect_state:
    mov dptr, #0x0128
    movx a, @dptr
    cjne a, #0xca, skip_update
    jb 0x00, compute_limit
    mov dptr, #0x0300
    movx a, @dptr
    jz skip_update
    setb 0xd4
    mov r0, a
    clr a
    movx @dptr, a
    inc dptr
    movx a, @dptr
    mov r1, a
    inc dptr
    movx a, @dptr
    mov r2, a
    inc dptr
    movx a, @dptr
    mov r3, a
    inc dptr
    movx a, @dptr
    mov r4, a
    inc dptr
    inc dptr
    movx @dptr, a
    setb 0x00

; Bank two. Limit the difference and store it back at 0200.
compute_limit:
    setb 0xd4
    mov dptr, #0x01d8
    movx a, @dptr
    mov r6, a
    inc dptr
    movx a, @dptr
    mov r7, a
    clr c
    mov a, r2
    subb a, r6
    mov r5, a
    mov a, r3
    subb a, r7
    jb 0xe7, clear_pending
    jz read_limit
    mov r5, #0xff
read_limit:
    mov dptr, #0x0200
    movx a, @dptr
    mov r7, a
    inc dptr
    movx a, @dptr
    jz limit_low
    mov r7, #0xff
limit_low:
    mov a, r7
    jz leave_bank
    clr c
    mov a, r5
    subb a, r7
    jc keep_delta
    jz keep_delta
    mov a, r7
    ajmp clip_limit
keep_delta:
    mov a, r5
clip_limit:
    mov r5, a
    clr c
    subb a, r4
    jc store_limit
    mov a, r4
    mov r5, a
    sjmp store_limit
skip_update:
    ajmp done_c0
clear_pending:
    clr 0x00
    setb 0x01
    mov r5, #0x00
store_limit:
    mov dptr, #0x0200
    mov a, r5
    movx @dptr, a
    inc dptr
    clr a
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    inc dptr
    movx @dptr, a
leave_bank:
    clr 0xd4
done_c0:
    ajmp ack_c0

; C4 path. Conditional 16-bit comparison for state 45.
compare_pair_80:
    mov dptr, #0x0128
    movx a, @dptr
    cjne a, #0x45, done_c4
    mov dptr, #0x0000
    movx a, @dptr
    movx @dptr, a
    mov r7, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    mov r6, a
    mov dptr, #0x0080
    movx a, @dptr
    mov r5, a
    inc dptr
    movx a, @dptr
    mov r4, a
    mov a, r7
    clr c
    subb a, r5
    mov a, r6
    subb a, r4
    jnb 0xe7, done_c4
    mov dptr, #0x0087
    movx @dptr, a
done_c4:
    ajmp ack_c4

; DE path. Apply a pending mask, then handle selected states.
service_de:
    jnb 0x01, check_de_flags
    clr 0x01
    setb 0xd4
    mov dptr, #0x01f0
    movx a, @dptr
    orl a, r0
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    mov dptr, #0x01f7
    movx @dptr, a
    clr 0xd4
check_de_flags:
    mov dptr, #0x00e8
    movx a, @dptr
    jnb 0xe2, done_de
    mov dptr, #0x0138
    movx a, @dptr
    cjne a, #0xca, check_c9
    sjmp merge_state
check_c9:
    cjne a, #0xc9, check_cb
    sjmp merge_state
check_cb:
    cjne a, #0xcb, check_cc
    sjmp merge_state
check_cc:
    cjne a, #0xcc, check_cd
    sjmp merge_state
check_cd:
    cjne a, #0xcd, check_af
    sjmp merge_state
check_af:
    cjne a, #0xaf, done_de
merge_state:
    mov dptr, #0x01f0
    movx a, @dptr
    orl a, #0x04
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    mov dptr, #0x01f7
    movx @dptr, a
    mov dptr, #0x00e8
    movx a, @dptr
    clr 0xe6
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    mov dptr, #0x00ef
    movx @dptr, a
done_de:
    ajmp ack_de

; C7 path. The byte at 7F carries a request from the C6 path.
service_c7:
    mov a, 0x7f
    jz compare_flags
    mov dptr, #0x0128
    mov a, #0x4b
    movx @dptr, a
    mov dptr, #0x012f
    movx @dptr, a
    mov 0x7f, #0x00
    mov dptr, #0x0280
    movx a, @dptr
    rl a
    rl a
    mov r0, a
    mov dptr, #0x0240
    movx a, @dptr
    orl a, r0
    mov dptr, #0x00f0
    movx @dptr, a
    mov dptr, #0x00f7
    movx @dptr, a
    mov dptr, #0x0298
    movx a, @dptr
    mov dptr, #0x01a8
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx a, @dptr
    movx @dptr, a
    inc dptr
    movx @dptr, a
done_c7:
    ajmp ack_c7
compare_flags:
    jb 0x01, done_c7
    mov dptr, #0x0128
    movx a, @dptr
    cjne a, #0xca, done_c7
    mov dptr, #0x0249
    movx a, @dptr
    mov 0x21, a
    mov dptr, #0x0038
    movx a, @dptr
    jb 0xe0, check_set
    jb 0x0a, done_c7
    sjmp clear_high_delta
check_set:
    jnb 0x0a, done_c7
clear_high_delta:
    mov dptr, #0x02c0
    clr a
    movx @dptr, a
    inc dptr
    movx @dptr, a
    inc dptr
    movx @dptr, a
    inc dptr
    mov a, #0xff
    movx @dptr, a
    inc dptr
    movx @dptr, a
    inc dptr
    movx @dptr, a
    inc dptr
    movx @dptr, a
    sjmp done_c7

; C6 path. Follow an offset into page 08 and test the current request.
service_c6:
    mov dptr, #0x0138
    movx a, @dptr
    anl a, #0xfe
    cjne a, #0xca, done_c6
    mov dptr, #0x0270
    movx a, @dptr
    mov r1, a
    mov 0x82, a
    mov 0x83, #0x08
    movx a, @dptr
    cpl a
    anl a, #0x03
    jz done_c6
    mov dptr, #0x0060
    movx a, @dptr
    jz done_c6
    add a, #0x02
    mov r0, a
    mov dptr, #0x0278
    movx a, @dptr
    jz done_c6
    subb a, r0
    jnz done_c6
    mov a, #0x47
    movx @dptr, a
    mov dptr, #0x01f1
    movx a, @dptr
    jb 0xe6, done_c6
    mov dptr, #0x012f
    movx @dptr, a
    mov dptr, #0x0040
    clr a
    movx @dptr, a
    mov dptr, #0x0047
    movx @dptr, a
    mov 0x82, r1
    mov 0x83, #0x08
    movx a, @dptr
    anl a, #0xef
    movx @dptr, a
    mov 0x7f, #0xff
done_c6:
    ajmp ack_c6

.section io
reset_vector:
    ljmp init
external_interrupt:
    sjmp interrupt

; The immediate comparison takes the first setup branch. Keep both encodings.
init:
    mov 0x80, #0xff
    mov 0x90, #0xff
    mov 0xa0, #0xff
    mov 0xb0, #0xff
    mov a, #0x80
    cjne a, #0x80, alternate_setup
    mov 0xc0, #0xa0
    mov 0xd8, #0x08
    mov 0xd8, #0x01
    sjmp setup_buffers
alternate_setup:
    mov 0xc0, #0x80
    mov 0xc0, #0x20
    mov 0xd8, #0x08
    mov 0xd8, #0x01

; Shared RAM. 40 is the request length and 46 is the completion flag.
; Receive and transmit windows begin at 50 and 68, each 24 bytes long.
setup_buffers:
    mov r0, #0x50
    mov r1, #0x68
    mov r2, #0x00
    mov r3, #0x18
    mov 0x46, #0x00
    mov 0x47, #0x00
    mov 0x40, #0x00
    mov 0x41, #0x00
    clr 0x85
    mov r4, #0x01
    setb 0x88
    clr 0x89
    mov 0xa8, #0x81
idle:
    sjmp idle

; Raise both selects. The last transmit byte at 7F chooses the special path.
interrupt:
    setb 0xa3
    setb 0xa0
    mov a, #0x68
    add a, #0x17
    mov r0, a
    mov a, @r0
    cjne a, #0xaa, ordinary
    mov r4, #0x01
    lcall special
    ljmp done
ordinary:
    mov r4, #0x01
    mov a, 0x40
    jz done
    mov r1, #0x68
    mov r0, #0x50
    mov r6, a
    lcall transfer

; Notify the host through 9E, then wait for it to clear 46 before returning.
done:
    setb 0x87
    setb 0xa3
    mov 0x46, #0x01
    mov 0x9e, #0x01
    mov 0x9e, #0x00
    clr a
wait_ack:
    cjne a, 0x46, wait_ack
    reti

; R6 counts bytes. Mode 11 chooses the second select and extra delay.
; Other modes use the reader select at bit A3. R3 counts down to pointer wrap.
transfer:
    mov r3, #0x18
    mov a, r0
    mov r2, a
    mov a, #0x68
    add a, #0x17
    mov r0, a
    mov a, @r0
    cjne a, #0x11, select_reader
    clr 0xa0
    mov r4, #0x02
    mov r5, #0x48
select_delay:
    djnz r5, select_delay
    ljmp restore_pointer
select_reader:
    clr 0xa3
restore_pointer:
    mov a, r2
    mov r0, a

; Shift out MSB first on bit 87. Clock on 85, sample bit 90 on the rising edge.
next_byte:
    mov r7, #0x08
    mov a, @r1
    rlc a
clock_bit:
    clr 0x85
    mov 0x87, c
    nop
    nop
    nop
    nop
    setb 0x85
    mov c, 0x90
    rlc a
    djnz r7, clock_bit
    mov @r0, a
    clr 0x85
    mov r5, #0x48
byte_delay:
    djnz r5, byte_delay
    mov a, r4
    cjne a, #0x02, advance
    mov r5, #0x00
extra_delay:
    djnz r5, extra_delay
advance:
    djnz r3, no_wrap
    mov r0, #0x50
    mov r1, #0x68
    mov r3, #0x18
    sjmp next_transfer
no_wrap:
    inc r0
    inc r1
next_transfer:
    djnz r6, next_byte
    setb 0x87
    setb 0xa3
    setb 0xa0
    clr 0x85
    mov r4, #0x01
    ret

; Special path, selected by AA. Register names assume SLRC610 serial framing.
; Read TxDataNum, then replace its three low bits with 2.
special:
    mov r1, #0x68
    mov @r1, #0x5d
    inc r1
    mov @r1, #0x00
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    mov r0, #0x50
    inc r0
    mov a, @r0
    anl a, #0xf8
    orl a, #0x02
    mov r1, #0x68
    mov @r1, #0x5c
    inc r1
    mov @r1, a
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer

; Set frame control and receive bit control, then issue Idle.
frame_setup:
    mov r1, #0x68
    mov @r1, #0x66
    inc r1
    mov @r1, #0x02
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    mov r1, #0x68
    mov @r1, #0x18
    inc r1
    mov @r1, #0x85
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    mov r1, #0x68
    mov @r1, #0x00
    inc r1
    mov @r1, #0x00
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer

; Read three FIFO octets into 58 through 5A. Only the first two feed the shift.
fifo_input:
    mov r1, #0x68
    mov @r1, #0x0b
    inc r1
    mov @r1, #0x00
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    mov r1, #0x58
    mov r0, #0x50
    inc r0
    mov a, @r0
    mov @r1, a
    mov r1, #0x68
    mov @r1, #0x0b
    inc r1
    mov @r1, #0x00
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    mov r1, #0x59
    mov r0, #0x50
    inc r0
    mov a, @r0
    mov @r1, a
    mov r1, #0x68
    mov @r1, #0x0b
    inc r1
    mov @r1, #0x00
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    mov r1, #0x5a
    mov r0, #0x50
    inc r0
    mov a, @r0
    mov @r1, a

; Build three outgoing octets at 71 through 73 from those two bytes.
pack_reply:
    mov r1, #0x70
    mov @r1, #0x0a
    inc r1
    mov r0, #0x58
    mov a, @r0
    rr a
    rr a
    anl a, #0x3f
    orl a, #0x40
    mov @r1, a
    inc r1
    mov a, @r0
    rl a
    rl a
    rl a
    rl a
    rl a
    rl a
    anl a, #0xc0
    mov @r1, a
    inc r0
    mov a, @r0
    rr a
    rr a
    anl a, #0x3f
    orl a, @r1
    mov @r1, a
    mov a, @r0
    rl a
    rl a
    rl a
    rl a
    rl a
    rl a
    anl a, #0xc0
    inc r1
    mov @r1, a

; Read FIFO control and request a flush.
flush_fifo:
    mov r1, #0x68
    mov @r1, #0x05
    inc r1
    mov @r1, #0x00
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    mov r0, #0x50
    inc r0
    mov a, @r0
    orl a, #0x10
    mov r1, #0x68
    mov @r1, #0x04
    inc r1
    mov @r1, a
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer

; Send three short FIFO transfers, each with its own address octet.
; Finish with the transceive command. These instructions are assembled only.
fifo_output:
    mov r6, #0x02
    mov r1, #0x70
    mov @r1, #0x0a
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    mov r6, #0x02
    mov r1, #0x71
    mov @r1, #0x0a
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    mov r6, #0x02
    mov r1, #0x72
    mov @r1, #0x0a
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    mov r1, #0x68
    mov @r1, #0x00
    inc r1
    mov @r1, #0x07
    mov r6, #0x02
    mov r1, #0x68
    mov r0, #0x50
    mov r3, #0x18
    lcall transfer
    ret
