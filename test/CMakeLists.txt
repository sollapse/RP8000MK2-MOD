# The emulator test: QEMU's mps2-an385 (a Cortex-M3) runs firmware code from
# the stock and from the patched image under a test harness (harness.c,
# harness_asm.S): the MIDI packet dispatcher, the dials' filter and handlers,
# the button task, the LED update, the refresh of the pads, the options menu,
# the loading and storing of the settings, the main loop's call at 0x61F2 and
# the functions the other hooks are in, with stand-ins for the ADC task, the
# strobe's timer and the flash memory's functions.
# run_tests.py checks every step against a model of each firmware. It needs
# Python 3 and qemu-system-arm (QEMU_SYSTEM_ARM).
find_package(Python3 COMPONENTS Interpreter)
set(qemu_paths "")
if(CMAKE_HOST_WIN32)
  list(APPEND qemu_paths "$ENV{ProgramFiles}/qemu")
endif()
find_program(QEMU_SYSTEM_ARM NAMES qemu-system-arm PATHS ${qemu_paths} DOC "qemu-system-arm, for the emulator test")
if(NOT Python3_Interpreter_FOUND OR NOT QEMU_SYSTEM_ARM)
  message(STATUS "Emulator test: off (it needs Python 3 and qemu-system-arm; set QEMU_SYSTEM_ARM to QEMU's)")
  return()
endif()
message(STATUS "Emulator test: ${QEMU_SYSTEM_ARM}")

# The harness, for the Cortex-M3. Its C is compiled by the toolchain's compiler
# driver as the assembly is (LANGUAGE ASM), so the test needs no C setup.
set(harness_cpu -mcpu=cortex-m3 -mthumb)
set_source_files_properties(harness.c PROPERTIES LANGUAGE ASM
  COMPILE_OPTIONS "-O2;-ffreestanding;-fno-builtin;-mno-unaligned-access;-Wall;-Wextra")
add_executable(harness harness.c harness_asm.S)
set_target_properties(harness PROPERTIES SUFFIX .elf LINKER_LANGUAGE ASM
                      LINK_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/harness.ld")
target_compile_options(harness PRIVATE ${harness_cpu})
target_link_options(harness PRIVATE ${harness_cpu} ${target_flag} -nostdlib "-T${CMAKE_CURRENT_SOURCE_DIR}/harness.ld")

set(harness_bin "${CMAKE_CURRENT_BINARY_DIR}/harness.bin")
add_custom_command(
  OUTPUT "${harness_bin}"
  COMMAND "${CMAKE_OBJCOPY}" -O binary --only-section=.text $<TARGET_FILE:harness> "${harness_bin}"
  DEPENDS harness
  VERBATIM)
add_custom_target(harness_bin ALL DEPENDS "${harness_bin}")

add_test(NAME emulator
         COMMAND "${Python3_EXECUTABLE}" -I "${CMAKE_CURRENT_SOURCE_DIR}/run_tests.py"
                 "${stock}" "${OUTPUT_FILE}" "${harness_bin}" "${QEMU_SYSTEM_ARM}" "${CMAKE_CURRENT_BINARY_DIR}/emulator")
set_tests_properties(emulator PROPERTIES TIMEOUT 600)
