/* The harness lives after the 128 KiB firmware image, in the mps2-an385's RAM
   at 0, starting with its vector table; run_tests.py puts the scenario table
   after it, at 0x30000. Its own RAM is above the firmware's
   (0x20000000-0x20002FFF), and the word at adc_task_calls counts the calls of
   the stand-in that run_tests.py puts in place of the ADC task. */
ENTRY(harness_reset)
SECTIONS
{
  .text 0x00020000 : { KEEP(*(.vectors)) *(.text.harness_reset) *(.text*) *(.rodata*) }
  .bss 0x20100000 (NOLOAD) : { __bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4); __bss_end = .; }
  .data 0x20180000 : { *(.data*) }
  /DISCARD/ : { *(.ARM.attributes) *(.comment) *(.ARM.exidx*) }
}
__stack_top = 0x20200000;
scenarios = 0x00030000;
adc_task_calls = 0x201F0000;
ASSERT(SIZEOF(.text) <= 0x10000, "the harness has to fit below the scenario table at 0x30000")
ASSERT(SIZEOF(.data) == 0, "the harness has no startup copy for initialized data")
