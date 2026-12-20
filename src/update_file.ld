/* The whole update file, from the stock file in pieces around the patch
   (update_file.s, written by cmake/update_file.cmake) and the patch's sections,
   in address order. The flash image sits at its flash addresses (from 0) and
   loads after the 0x30-byte header (load address 0x30), so objcopy -O binary,
   which orders by load address, writes the update file: header, then image. */
ENTRY(midi_in)
PHDRS { image PT_LOAD; header PT_LOAD; }
SECTIONS
{
  .image 0x00000000 : AT(0x30)
  {
    KEEP(*(.stock.0))
    KEEP(*(.hook.61f2))
    KEEP(*(.stock.1))
    KEEP(*(.hook.8ea2))
    KEEP(*(.stock.2))
    KEEP(*(.patch))
    KEEP(*(.checksum))
    KEEP(*(.stock.3))
  } :image
  .header 0x00100000 : AT(0) { KEEP(*(.stock.header)) } :header
  /DISCARD/ : { *(.text*) *(.data*) *(.bss*) *(.ARM.exidx*) *(.note*) }
}
ASSERT(SIZEOF(.header) == 0x30, "the update file's header is 0x30 bytes")
ASSERT(SIZEOF(.image) == 0x20000, "the flash image is 128 KiB: a section's alignment moved the patch")
