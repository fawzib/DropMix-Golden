"""Local collection for the preserved v21 game. See board.Edits.native.

scan.map after the two swap banks: +4 home, +5 collection dirty, +6 UI dirty,
+8 .. +65543 one byte per printed CTI (0 unknown, 1 available, 2 owned).
"""

# BluetoothBoardReader's final List<CardTag> before CardSlots.SetSlotStack.
# Both ABIs use 24-byte tags. Read all entries, including CTI-only scans,
# and preserve the list, GUIDs, caller arguments and normal play path.
# A detail reply already in flight when Swaps opens can outlive the summary.
# Drop that placement before collection and playback, but always deliver lifts.
SCAN64 = """
    adrp x8, #0x2d92000
    ldr x8, [x8, #0x460]
    cbz x8, done
    cbz x2, done
    ldr x9, [x2, #16]
    cbz x9, done
    ldr w10, [x2, #24]
    cbz w10, done
    add x11, x8, #0x50000
    ldrb w11, [x11, #0x88]
    cbz w11, collect
    ret
collect:
    ldr w11, [x9, #24]
    cmp w10, w11
    b.hi done
    add x8, x8, #0x40000
    add x9, x9, #32
next:
    cbz w10, done
    sub w10, w10, #1
    ldr w11, [x9], #24
    lsr w12, w11, #16
    cbnz w12, next
    add x11, x8, x11
    ldrb w12, [x11, #8]
    cmp w12, #1
    b.ne next
    mov w13, #2
    strb w13, [x11, #8]
    strb w12, [x8, #5]
    b next
done:
    b #0x1d0b058
"""
SCAN32 = """
    push {r4, r5, r6, r7}
    relative r4 2824d08
    ldr r4, [r4]
    cmp r4, #0
    cmpne r2, #0
    beq done
    ldr r5, [r2, #8]
    cmp r5, #0
    beq done
    ldr r6, [r2, #12]
    cmp r6, #0
    beq done
    add r7, r4, #0x50000
    ldrb r7, [r7, #0x88]
    cmp r7, #0
    popne {r4, r5, r6, r7}
    bxne lr
    ldr r7, [r5, #12]
    cmp r6, r7
    bhi done
    add r4, r4, #0x40000
    add r5, r5, #16
next:
    subs r6, r6, #1
    bmi done
    ldr r7, [r5], #24
    lsrs ip, r7, #16
    bne next
    add r7, r4, r7
    ldrb ip, [r7, #8]
    cmp ip, #1
    bne next
    strb ip, [r4, #5]
    mov ip, #2
    strb ip, [r7, #8]
    b next
done:
    pop {r4, r5, r6, r7}
    b #0x1c14fa4
"""

# CardCollection.Update runs on the Unity thread. Reuse the collection
# response handler's stack frame, generic metadata initialization, HashSet
# and OnCollectionUpdated event. Skip JSON, network and analytics. Use one
# normalized ulong per CTI so the game can do its usual playlist counting
# without keeping any physical card serial numbers.
UPDATE64 = """
    adrp x8, #0x2d92000
    ldr x8, [x8, #0x460]
    cbz x8, done
    add x8, x8, #0x40000
    ldrb w9, [x8, #5]
    cbz w9, done
    b #0x178fe18
done:
    ret
"""
UPDATE32 = """
    relative r1 2824d08
    ldr r1, [r1]
    cmp r1, #0
    bxeq lr
    add r1, r1, #0x40000
    ldrb r1, [r1, #5]
    cmp r1, #0
    bne #0x1595d7c
    bx lr
"""
LOAD64 = """
    adrp x20, #0x2d92000
    ldr x20, [x20, #0x460]
    cbnz x20, mapped
    b #0x1793be0
mapped:
    add x20, x20, #0x40000
    strb wzr, [x20, #5]
    mov x0, x19
    bl #0x1799040
    mov x21, xzr
    adrp x22, #0x2b97000
    ldr x22, [x22, #0x450]
    add x23, x20, #8
next:
    ldrb w8, [x23, x21]
    cmp w8, #2
    b.ne skip
    ldr x0, [x19, #0x28]
    lsl x1, x21, #48
    ldr x2, [x22]
    bl #0xbd4a1c
skip:
    add x21, x21, #1
    cmp x21, #0x10000
    b.lo next
    mov w8, #1
    strb w8, [x20, #6]
    ldr w8, [x19, #0x48]
    cbnz w8, notify
    mov x0, x19
    bl #0x1793c34
notify:
    b #0x1793bfc
"""
LOAD32 = """
    relative r5 2824d08
    ldr r5, [r5]
    cmp r5, #0
    beq #0x159aa40
    add r5, r5, #0x40000
    mov r6, #0
    strb r6, [r5, #5]
    ldr r4, [sp, #0x10]
    mov r0, r4
    bl #0x15a13c8
    relative r7 2733208
    ldr r7, [r7]
    add r8, r5, #8
next:
    ldrb r0, [r8, r6]
    cmp r0, #2
    bne skip
    ldr r0, [r7]
    str r0, [sp]
    ldr r0, [r4, #0x14]
    mov r2, #0
    lsl r3, r6, #16
    bl #0x7d9c04
skip:
    add r6, r6, #1
    cmp r6, #0x10000
    blo next
    mov r0, #1
    strb r0, [r5, #6]
    ldr r0, [r4, #0x24]
    cmp r0, #0
    bne notify
    mov r0, r4
    bl #0x159aab0
notify:
    b #0x159aa68
"""

# Refresh after a scan even while the Collection screen is open.
VIEW64 = """
    ldrb w8, [x19, #0xb0]
    adrp x9, #0x2d92000
    ldr x9, [x9, #0x460]
    cbz x9, done
    add x9, x9, #0x40000
    ldrb w10, [x9, #6]
    orr w8, w8, w10
    strb wzr, [x9, #6]
done:
    b #0x1113558
"""
VIEW32 = """
    ldrb r0, [r4, #0x60]
    relative r1 2824d08
    ldr r1, [r1]
    cmp r1, #0
    beq done
    add r1, r1, #0x40000
    ldrb r2, [r1, #6]
    orr r0, r0, r2
    mov r2, #0
    strb r2, [r1, #6]
done:
    b #0xdc5084
"""

# The lookup still has its original caller's LR. GUIDToCardId also
# tail-calls it. Only CardCollection calls need printed CTIs.
PRINT64 = """
    mov w21, w1
    adrp x9, #0x178c000
    sub x9, x30, x9
    cmp x9, #0xe000
    b.hs swap
    b #0x16b1d3c
swap:
"""
PRINT32 = """
    mov r9, r1
    relative r2 1591000
    sub r2, lr, r2
    cmp r2, #0x11000
    blo #0x148a370
"""


def install(is64, hook, patch):
    if is64:
        hook(0x16e17bc, "bl #0x1d0b058", SCAN64, "bl")
        hook(0x179810c, "stp x20, x19, [sp, #-0x20]!", UPDATE64)
        patch(0x178fe18, "stp x24, x23, [sp, #-0x40]!", "b #0x1793a0c")
        hook(0x1793a54, "adrp x8, #0x2bd7000", LOAD64)
        hook(0x1113554, "ldrb w8, [x19, #0xb0]", VIEW64)
        # Normalize physical GUIDs in IsInCollection and GetUnownedCardCount.
        for site in (0x178ff78, 0x1792af0):
            op = "b" if site == 0x178ff78 else "bl"
            hook(site, op + " #0xbd4d08", "and x1,x1,#0xffff000000000000\nb #0xbd4d08", op)
        # Only Cards and Collection have an offline provider. Leave actual
        # Google sign-in, account settings and online requests signed out.
        for site in (0x10efb38, 0x10efc2c, 0x110e2a8, 0x1113518, 0x1113628):
            patch(site, "bl #0x1bc8174", "mov w0, #1")
        patch(0x10f6334, "stp x28, x27, [sp, #-0x60]!", "ret")
    else:
        hook(0x14c51a8, "bl #0x1c14fa4", SCAN32, "bl")
        hook(0x15a0060, "push {r4,r5,fp,lr}", UPDATE32)
        patch(0x1595d7c, "push {r4-r9,fp,lr}", "b #0x159a7d8")
        hook(0x159a81c, "ldr r0, [pc, #0x274]", LOAD32)
        hook(0xdc5080, "ldrb r0, [r4, #0x60]", VIEW32)
        for site in (0x1595f0c, 0x15995d4):
            hook(site, "bl #0x7d9f38", "mov r2,#0\nmovw ip,#0xffff\nbic r3,r3,ip\nb #0x7d9f38", "bl")
        for site in (0xd98934, 0xd98a88, 0xdbea30, 0xdc503c, 0xdc5188):
            patch(site, "bl #0x1a9495c", "mov r0, #1")
        patch(0xda0648, "push {r4-r10,fp,lr}", "bx lr")

# Replace just the scan instructions in each locale, preserving the format
# arguments and every other string's original index and data offset.
SCAN_HELP = {
    953: "Lege Karten auf die DropMix-Spielbasis. Deine Sammlung wird automatisch auf diesem Gerät gespeichert. Maximal {0} Karten pro Platz und {1} insgesamt.",
    5474: "Połóż karty na konsoli DropMix. Kolekcja zapisuje się automatycznie na tym urządzeniu. Maksymalnie {0} kart na pole i {1} łącznie.",
    5531: "Metti le carte sulla board di DropMix. La collezione viene salvata automaticamente sul dispositivo. Massimo {0} carte per spazio e {1} in totale.",
    7238: "Coloca las cartas en el tablero de DropMix. Tu colección se guarda automáticamente en este dispositivo. Máximo {0} cartas por espacio y {1} en total.",
    7489: "Coloca as cartas na mesa DropMix. A coleção é guardada automaticamente neste dispositivo. Máximo de {0} cartas por casa e {1} no total.",
    8316: "Legg kort på DropMix-brettet. Samlingen lagres automatisk på denne enheten. Maksimalt {0} kort per plass og {1} totalt.",
    8638: "Leg kaarten op het DropMix-bord. Je collectie wordt automatisch op dit apparaat opgeslagen. Maximaal {0} kaarten per vak en {1} in totaal.",
    9003: "Place cards on the DropMix board. Scanned cards are saved automatically to your collection on this device.\n\nUse up to {0} cards per slot and {1} cards in total. Each printed card counts once, even with swaps on.",
    9328: "Aseta kortit DropMix-laudalle. Kokoelmasi tallentuu automaattisesti tälle laitteelle. Enintään {0} korttia paikkaa kohti ja yhteensä {1} korttia.",
    9699: "Placez les cartes sur le plateau DropMix. La collection est enregistrée automatiquement sur cet appareil. Maximum de {0} cartes par emplacement et {1} au total.",
    11738: "Coloque as cartas no tabuleiro DropMix. A coleção é salva automaticamente neste dispositivo. Máximo de {0} cartas por espaço e {1} no total.",
    12025: "Coloca las cartas en el tablero de DropMix. Tu colección se guarda automáticamente en este dispositivo. Máximo {0} cartas por hueco y {1} en total.",
    12629: "Lägg kort på DropMix-brädet. Samlingen sparas automatiskt på den här enheten. Högst {0} kort per ruta och {1} totalt.",
}


def instructions(edits):
    import struct
    entries, _, strings = struct.unpack_from("<III", edits.data, 8)
    replacements = dict(SCAN_HELP)
    replacements[4002] = "Scan cards on the board to add them automatically to your local collection."
    replacements[4791] = "Your collection is saved on this device. Scanning a card adds it once, even if you swap it for a different song."
    for index, text in replacements.items():
        entry = entries + index * 8
        length, offset = struct.unpack_from("<II", edits.data, entry)
        encoded = text.encode("utf-8")
        assert len(encoded) <= length, index
        edits.replace(entry, 4, struct.pack("<I", len(encoded)))
        edits.replace(strings + offset, len(encoded), encoded)
