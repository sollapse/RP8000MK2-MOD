/* The patch alone, at its addresses in the RP-8000 MK2 firmware 1.13 image
   (flash at 0): the hooks, the functions in place of ones that nothing calls
   (SPARE in cmake/update_file.cmake), then the code. The update programs
   0x4000-0x12FFF; the stock code ends at 0x10B4F and flash is erased from
   0x10B50. The byte after the code is the checksum byte: 0xFF here, set by the
   build so that the image's bytes keep their sum of 0 mod 256. */
ENTRY(midi_in)
PHDRS
{
  hook_428c PT_LOAD; hook_42a2 PT_LOAD; hook_42ea PT_LOAD; spare_43e8 PT_LOAD; hook_4a48 PT_LOAD; hook_4c54 PT_LOAD;
  hook_53c8 PT_LOAD; spare_5444 PT_LOAD; spare_5554 PT_LOAD; hook_563c PT_LOAD; hook_5648 PT_LOAD; hook_5cca PT_LOAD;
  hook_604a PT_LOAD; hook_6076 PT_LOAD; hook_6090 PT_LOAD; hook_609e PT_LOAD; spare_6118 PT_LOAD; hook_61de PT_LOAD;
  hook_61e6 PT_LOAD; hook_61ea PT_LOAD; hook_61f2 PT_LOAD; hook_63c6 PT_LOAD; hook_674e PT_LOAD; hook_676c PT_LOAD;
  spare_6924 PT_LOAD; spare_6c1c PT_LOAD; spare_6fc0 PT_LOAD; spare_732c PT_LOAD; hook_7812 PT_LOAD;
  hook_7840 PT_LOAD; spare_7bb8 PT_LOAD; hook_89b4 PT_LOAD; hook_8ea2 PT_LOAD; hook_9dda PT_LOAD; hook_af0a PT_LOAD;
  hook_af10 PT_LOAD; hook_af60 PT_LOAD; hook_af66 PT_LOAD; hook_afec PT_LOAD; hook_b04c PT_LOAD; spare_b0e4 PT_LOAD;
  hook_b57a PT_LOAD; hook_b582 PT_LOAD; spare_b640 PT_LOAD; hook_b8be PT_LOAD; hook_b8f8 PT_LOAD; hook_b908 PT_LOAD;
  hook_b960 PT_LOAD; hook_b968 PT_LOAD; hook_b970 PT_LOAD; hook_bd3a PT_LOAD; hook_be00 PT_LOAD; hook_be90 PT_LOAD;
  hook_becc PT_LOAD; hook_c180 PT_LOAD; hook_c35a PT_LOAD; hook_c6b6 PT_LOAD; hook_c73c PT_LOAD; hook_cbe6 PT_LOAD;
  hook_cdce PT_LOAD; hook_cdfc PT_LOAD; spare_d3a0 PT_LOAD; spare_d448 PT_LOAD; spare_d638 PT_LOAD;
  spare_d6c0 PT_LOAD; spare_d784 PT_LOAD; spare_d920 PT_LOAD; spare_d960 PT_LOAD; spare_dc24 PT_LOAD;
  spare_dfec PT_LOAD; spare_e2ac PT_LOAD; spare_e304 PT_LOAD; spare_e370 PT_LOAD; spare_e460 PT_LOAD;
  spare_e66c PT_LOAD; spare_f078 PT_LOAD; spare_f0a8 PT_LOAD; spare_f7f4 PT_LOAD; spare_f8b4 PT_LOAD;
  spare_f93c PT_LOAD; spare_f9a0 PT_LOAD; hook_10a94 PT_LOAD; patch PT_LOAD;
}
SECTIONS
{
  .hook.428c 0x0000428C : { KEEP(*(.hook.428c)) } :hook_428c
  .hook.42a2 0x000042A2 : { KEEP(*(.hook.42a2)) } :hook_42a2
  .hook.42ea 0x000042EA : { KEEP(*(.hook.42ea)) } :hook_42ea
  .spare.43e8 0x000043E8 : { KEEP(*(.spare.43e8)) } :spare_43e8
  .hook.4a48 0x00004A48 : { KEEP(*(.hook.4a48)) } :hook_4a48
  .hook.4c54 0x00004C54 : { KEEP(*(.hook.4c54)) } :hook_4c54
  .hook.53c8 0x000053C8 : { KEEP(*(.hook.53c8)) } :hook_53c8
  .spare.5444 0x00005444 : { KEEP(*(.spare.5444)) } :spare_5444
  .spare.5554 0x00005554 : { KEEP(*(.spare.5554)) } :spare_5554
  .hook.563c 0x0000563C : { KEEP(*(.hook.563c)) } :hook_563c
  .hook.5648 0x00005648 : { KEEP(*(.hook.5648)) } :hook_5648
  .hook.5cca 0x00005CCA : { KEEP(*(.hook.5cca)) } :hook_5cca
  .hook.604a 0x0000604A : { KEEP(*(.hook.604a)) } :hook_604a
  .hook.6076 0x00006076 : { KEEP(*(.hook.6076)) } :hook_6076
  .hook.6090 0x00006090 : { KEEP(*(.hook.6090)) } :hook_6090
  .hook.609e 0x0000609E : { KEEP(*(.hook.609e)) } :hook_609e
  .spare.6118 0x00006118 : { KEEP(*(.spare.6118)) } :spare_6118
  .hook.61de 0x000061DE : { KEEP(*(.hook.61de)) } :hook_61de
  .hook.61e6 0x000061E6 : { KEEP(*(.hook.61e6)) } :hook_61e6
  .hook.61ea 0x000061EA : { KEEP(*(.hook.61ea)) } :hook_61ea
  .hook.61f2 0x000061F2 : { KEEP(*(.hook.61f2)) } :hook_61f2
  .hook.63c6 0x000063C6 : { KEEP(*(.hook.63c6)) } :hook_63c6
  .hook.674e 0x0000674E : { KEEP(*(.hook.674e)) } :hook_674e
  .hook.676c 0x0000676C : { KEEP(*(.hook.676c)) } :hook_676c
  .spare.6924 0x00006924 : { KEEP(*(.spare.6924)) } :spare_6924
  .spare.6c1c 0x00006C1C : { KEEP(*(.spare.6c1c)) } :spare_6c1c
  .spare.6fc0 0x00006FC0 : { KEEP(*(.spare.6fc0)) } :spare_6fc0
  .spare.732c 0x0000732C : { KEEP(*(.spare.732c)) } :spare_732c
  .hook.7812 0x00007812 : { KEEP(*(.hook.7812)) } :hook_7812
  .hook.7840 0x00007840 : { KEEP(*(.hook.7840)) } :hook_7840
  .spare.7bb8 0x00007BB8 : { KEEP(*(.spare.7bb8)) } :spare_7bb8
  .hook.89b4 0x000089B4 : { KEEP(*(.hook.89b4)) } :hook_89b4
  .hook.8ea2 0x00008EA2 : { KEEP(*(.hook.8ea2)) } :hook_8ea2
  .hook.9dda 0x00009DDA : { KEEP(*(.hook.9dda)) } :hook_9dda
  .hook.af0a 0x0000AF0A : { KEEP(*(.hook.af0a)) } :hook_af0a
  .hook.af10 0x0000AF10 : { KEEP(*(.hook.af10)) } :hook_af10
  .hook.af60 0x0000AF60 : { KEEP(*(.hook.af60)) } :hook_af60
  .hook.af66 0x0000AF66 : { KEEP(*(.hook.af66)) } :hook_af66
  .hook.afec 0x0000AFEC : { KEEP(*(.hook.afec)) } :hook_afec
  .hook.b04c 0x0000B04C : { KEEP(*(.hook.b04c)) } :hook_b04c
  .spare.b0e4 0x0000B0E4 : { KEEP(*(.spare.b0e4)) } :spare_b0e4
  .hook.b57a 0x0000B57A : { KEEP(*(.hook.b57a)) } :hook_b57a
  .hook.b582 0x0000B582 : { KEEP(*(.hook.b582)) } :hook_b582
  .spare.b640 0x0000B640 : { KEEP(*(.spare.b640)) } :spare_b640
  .hook.b8be 0x0000B8BE : { KEEP(*(.hook.b8be)) } :hook_b8be
  .hook.b8f8 0x0000B8F8 : { KEEP(*(.hook.b8f8)) } :hook_b8f8
  .hook.b908 0x0000B908 : { KEEP(*(.hook.b908)) } :hook_b908
  .hook.b960 0x0000B960 : { KEEP(*(.hook.b960)) } :hook_b960
  .hook.b968 0x0000B968 : { KEEP(*(.hook.b968)) } :hook_b968
  .hook.b970 0x0000B970 : { KEEP(*(.hook.b970)) } :hook_b970
  .hook.bd3a 0x0000BD3A : { KEEP(*(.hook.bd3a)) } :hook_bd3a
  .hook.be00 0x0000BE00 : { KEEP(*(.hook.be00)) } :hook_be00
  .hook.be90 0x0000BE90 : { KEEP(*(.hook.be90)) } :hook_be90
  .hook.becc 0x0000BECC : { KEEP(*(.hook.becc)) } :hook_becc
  .hook.c180 0x0000C180 : { KEEP(*(.hook.c180)) } :hook_c180
  .hook.c35a 0x0000C35A : { KEEP(*(.hook.c35a)) } :hook_c35a
  .hook.c6b6 0x0000C6B6 : { KEEP(*(.hook.c6b6)) } :hook_c6b6
  .hook.c73c 0x0000C73C : { KEEP(*(.hook.c73c)) } :hook_c73c
  .hook.cbe6 0x0000CBE6 : { KEEP(*(.hook.cbe6)) } :hook_cbe6
  .hook.cdce 0x0000CDCE : { KEEP(*(.hook.cdce)) } :hook_cdce
  .hook.cdfc 0x0000CDFC : { KEEP(*(.hook.cdfc)) } :hook_cdfc
  .spare.d3a0 0x0000D3A0 : { KEEP(*(.spare.d3a0)) } :spare_d3a0
  .spare.d448 0x0000D448 : { KEEP(*(.spare.d448)) } :spare_d448
  .spare.d638 0x0000D638 : { KEEP(*(.spare.d638)) } :spare_d638
  .spare.d6c0 0x0000D6C0 : { KEEP(*(.spare.d6c0)) } :spare_d6c0
  .spare.d784 0x0000D784 : { KEEP(*(.spare.d784)) } :spare_d784
  .spare.d920 0x0000D920 : { KEEP(*(.spare.d920)) } :spare_d920
  .spare.d960 0x0000D960 : { KEEP(*(.spare.d960)) } :spare_d960
  .spare.dc24 0x0000DC24 : { KEEP(*(.spare.dc24)) } :spare_dc24
  .spare.dfec 0x0000DFEC : { KEEP(*(.spare.dfec)) } :spare_dfec
  .spare.e2ac 0x0000E2AC : { KEEP(*(.spare.e2ac)) } :spare_e2ac
  .spare.e304 0x0000E304 : { KEEP(*(.spare.e304)) } :spare_e304
  .spare.e370 0x0000E370 : { KEEP(*(.spare.e370)) } :spare_e370
  .spare.e460 0x0000E460 : { KEEP(*(.spare.e460)) } :spare_e460
  .spare.e66c 0x0000E66C : { KEEP(*(.spare.e66c)) } :spare_e66c
  .spare.f078 0x0000F078 : { KEEP(*(.spare.f078)) } :spare_f078
  .spare.f0a8 0x0000F0A8 : { KEEP(*(.spare.f0a8)) } :spare_f0a8
  .spare.f7f4 0x0000F7F4 : { KEEP(*(.spare.f7f4)) } :spare_f7f4
  .spare.f8b4 0x0000F8B4 : { KEEP(*(.spare.f8b4)) } :spare_f8b4
  .spare.f93c 0x0000F93C : { KEEP(*(.spare.f93c)) } :spare_f93c
  .spare.f9a0 0x0000F9A0 : { KEEP(*(.spare.f9a0)) } :spare_f9a0
  .hook.10a94 0x00010A94 : { KEEP(*(.hook.10a94)) } :hook_10a94
  .patch 0x00010B50 : { KEEP(*(.patch)) BYTE(0xFF) } :patch
  /DISCARD/ : { *(.text*) *(.data*) *(.bss*) *(.ARM.exidx*) *(.note*) }
}
