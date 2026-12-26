/* The patch alone, at its addresses in the RP-8000 MK2 firmware 1.13 image
   (flash at 0): the hooks, then the code. The update programs
   0x4000-0x12FFF; the stock code ends at 0x10B4F and flash is erased from
   0x10B50. The byte after the code is the checksum byte: 0xFF here, set by the
   build so that the image's bytes keep their sum of 0 mod 256. */
ENTRY(midi_in)
PHDRS
{
  hook_4a48 PT_LOAD; hook_563c PT_LOAD; hook_5648 PT_LOAD; hook_5cca PT_LOAD; hook_604a PT_LOAD;
  hook_6076 PT_LOAD; hook_6090 PT_LOAD; hook_609e PT_LOAD; hook_61de PT_LOAD; hook_61f2 PT_LOAD;
  hook_7812 PT_LOAD; hook_7840 PT_LOAD; hook_8ea2 PT_LOAD; hook_b57a PT_LOAD; hook_b582 PT_LOAD;
  hook_b8f8 PT_LOAD; hook_be00 PT_LOAD; hook_be90 PT_LOAD; hook_becc PT_LOAD; hook_c180 PT_LOAD;
  hook_c35a PT_LOAD; hook_c6b6 PT_LOAD; hook_c73c PT_LOAD; hook_10a94 PT_LOAD; patch PT_LOAD;
}
SECTIONS
{
  .hook.4a48 0x00004A48 : { KEEP(*(.hook.4a48)) } :hook_4a48
  .hook.563c 0x0000563C : { KEEP(*(.hook.563c)) } :hook_563c
  .hook.5648 0x00005648 : { KEEP(*(.hook.5648)) } :hook_5648
  .hook.5cca 0x00005CCA : { KEEP(*(.hook.5cca)) } :hook_5cca
  .hook.604a 0x0000604A : { KEEP(*(.hook.604a)) } :hook_604a
  .hook.6076 0x00006076 : { KEEP(*(.hook.6076)) } :hook_6076
  .hook.6090 0x00006090 : { KEEP(*(.hook.6090)) } :hook_6090
  .hook.609e 0x0000609E : { KEEP(*(.hook.609e)) } :hook_609e
  .hook.61de 0x000061DE : { KEEP(*(.hook.61de)) } :hook_61de
  .hook.61f2 0x000061F2 : { KEEP(*(.hook.61f2)) } :hook_61f2
  .hook.7812 0x00007812 : { KEEP(*(.hook.7812)) } :hook_7812
  .hook.7840 0x00007840 : { KEEP(*(.hook.7840)) } :hook_7840
  .hook.8ea2 0x00008EA2 : { KEEP(*(.hook.8ea2)) } :hook_8ea2
  .hook.b57a 0x0000B57A : { KEEP(*(.hook.b57a)) } :hook_b57a
  .hook.b582 0x0000B582 : { KEEP(*(.hook.b582)) } :hook_b582
  .hook.b8f8 0x0000B8F8 : { KEEP(*(.hook.b8f8)) } :hook_b8f8
  .hook.be00 0x0000BE00 : { KEEP(*(.hook.be00)) } :hook_be00
  .hook.be90 0x0000BE90 : { KEEP(*(.hook.be90)) } :hook_be90
  .hook.becc 0x0000BECC : { KEEP(*(.hook.becc)) } :hook_becc
  .hook.c180 0x0000C180 : { KEEP(*(.hook.c180)) } :hook_c180
  .hook.c35a 0x0000C35A : { KEEP(*(.hook.c35a)) } :hook_c35a
  .hook.c6b6 0x0000C6B6 : { KEEP(*(.hook.c6b6)) } :hook_c6b6
  .hook.c73c 0x0000C73C : { KEEP(*(.hook.c73c)) } :hook_c73c
  .hook.10a94 0x00010A94 : { KEEP(*(.hook.10a94)) } :hook_10a94
  .patch 0x00010C00 : { KEEP(*(.patch)) BYTE(0xFF) } :patch
  /DISCARD/ : { *(.text*) *(.data*) *(.bss*) *(.ARM.exidx*) *(.note*) }
}
