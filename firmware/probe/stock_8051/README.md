# PR03 peripheral programs

[Build both programs with the main firmware](../stock_c/README.md). The compilers use restricted C and the register layout of these particular 8051 programs. They share only the instruction encoder with the earlier assembler. They never open its assembly source or the reference image.

* [auxiliary.c](auxiliary.c) polls nine event bits and dispatches to handlers. [The auxiliary compiler](../../../tools/pr03_aux_c.py) parses C with pycparser, uses fixed registers, unrolls small loops and emits direct continuations for single-caller handlers. Carry and borrow chains depend on the preceding arithmetic. The physical meaning of several bus addresses remains unknown.
* [io.c](io.c) covers reset, external interrupt, initialization and transfers. [io.h](io.h) defines its constants and memory spaces. [The I/O compiler](../../../tools/pr03_io_c.py) handles the vector, branch, loop and byte operations used here.

The allocation comments name registers, bits and memory spaces. They affect code generation. These tools implement the stock subset only. Test new expressions independently and extend the compiler and tests before relying on new constructs. A desktop C syntax check cannot validate this target's register behavior.

The auxiliary program occupies 912 bytes and the I/O program occupies 534. Each program has a separate two-byte length. Some functions share a packed word at their boundary. The verifier compares after each byte-range substitution, including those odd offsets, and then repacks the complete programs from scratch.
