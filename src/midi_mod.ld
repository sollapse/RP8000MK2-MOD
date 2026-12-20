/* The patch alone, at its addresses in the RP-8000 MK2 firmware 1.13 image
   (flash at 0): the two hooks, then the code. The update programs
   0x4000-0x12FFF; the stock code ends at 0x10B4F and flash is erased from
   0x10B50. The byte after the code is the checksum byte: 0xFF here, set by the
   build so that the image's bytes keep their sum of 0 mod 256. */
ENTRY(midi_in)
PHDRS { hook_61f2 PT_LOAD; hook_8ea2 PT_LOAD; patch PT_LOAD; }
SECTIONS
{
  .hook.61f2 0x000061F2 : { KEEP(*(.hook.61f2)) } :hook_61f2
  .hook.8ea2 0x00008EA2 : { KEEP(*(.hook.8ea2)) } :hook_8ea2
  .patch 0x00010C00 : { KEEP(*(.patch)) BYTE(0xFF) } :patch
  /DISCARD/ : { *(.text*) *(.data*) *(.bss*) *(.ARM.exidx*) *(.note*) }
}
