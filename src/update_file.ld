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
    KEEP(*(.hook.4a48))
    KEEP(*(.stock.1))
    KEEP(*(.hook.563c))
    KEEP(*(.stock.2))
    KEEP(*(.hook.5648))
    KEEP(*(.stock.3))
    KEEP(*(.hook.5cca))
    KEEP(*(.stock.4))
    KEEP(*(.hook.604a))
    KEEP(*(.stock.5))
    KEEP(*(.hook.6076))
    KEEP(*(.stock.6))
    KEEP(*(.hook.6090))
    KEEP(*(.stock.7))
    KEEP(*(.hook.609e))
    KEEP(*(.stock.8))
    KEEP(*(.hook.61de))
    KEEP(*(.stock.9))
    KEEP(*(.hook.61f2))
    KEEP(*(.stock.10))
    KEEP(*(.hook.7812))
    KEEP(*(.stock.11))
    KEEP(*(.hook.7840))
    KEEP(*(.stock.12))
    KEEP(*(.hook.8ea2))
    KEEP(*(.stock.13))
    KEEP(*(.hook.b57a))
    KEEP(*(.stock.14))
    KEEP(*(.hook.b582))
    KEEP(*(.stock.15))
    KEEP(*(.hook.b8f8))
    KEEP(*(.stock.16))
    KEEP(*(.hook.be00))
    KEEP(*(.stock.17))
    KEEP(*(.hook.be90))
    KEEP(*(.stock.18))
    KEEP(*(.hook.becc))
    KEEP(*(.stock.19))
    KEEP(*(.hook.c180))
    KEEP(*(.stock.20))
    KEEP(*(.hook.c35a))
    KEEP(*(.stock.21))
    KEEP(*(.hook.c6b6))
    KEEP(*(.stock.22))
    KEEP(*(.hook.c73c))
    KEEP(*(.stock.23))
    KEEP(*(.hook.10a94))
    KEEP(*(.stock.24))
    KEEP(*(.patch))
    KEEP(*(.checksum))
    KEEP(*(.stock.25))
  } :image
  .header 0x00100000 : AT(0) { KEEP(*(.stock.header)) } :header
  /DISCARD/ : { *(.text*) *(.data*) *(.bss*) *(.ARM.exidx*) *(.note*) }
}
ASSERT(SIZEOF(.header) == 0x30, "the update file's header is 0x30 bytes")
ASSERT(SIZEOF(.image) == 0x20000, "the flash image is 128 KiB: a section's alignment moved the patch")
