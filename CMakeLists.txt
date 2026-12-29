# Builds the Reloop RP-8000 MK2 firmware 1.13 update file with MIDI control of
# START/STOP, speed, pitch, the pitch fader's range and the pads' colors, a
# fourth speed of 16 2/3 rpm (src/midi_mod.s), MIDI control of torque, brake
# time and more, whose options the turntable stores (src/settings.c,
# src/settings.s), and a control of the motor that brakes and starts quicker,
# holds the stopped platter, lets a hand start it and moves it by MIDI
# (src/motor.c, src/motor.s), from the stock update file RP8000mk2v113.bin; see
# README.md.
#
# Any GNU-compatible Arm toolchain that assembles for the Cortex-M0+ works. Pick
# one with a preset (CMakePresets.json) or a toolchain file from cmake/:
#
#   cmake --preset gcc                  (or clang; builds in build/gcc)
#   cmake --build --preset gcc
#
#   cmake -S . -B build -G Ninja -DCMAKE_TOOLCHAIN_FILE=cmake/toolchain-gcc.cmake
#   cmake -S . -B build -G Ninja -DCMAKE_TOOLCHAIN_FILE=cmake/toolchain-clang.cmake
#   cmake --build build
#
# toolchain-gcc.cmake uses arm-none-eabi-gcc and arm-none-eabi-objcopy;
# toolchain-clang.cmake uses clang with ld.lld, and llvm-objcopy. Both take the
# tools from PATH, or from the bin directory given as ARM_TOOLCHAIN_DIR or
# LLVM_TOOLCHAIN_DIR (a -D option or an environment variable). Without a
# toolchain file, set CMAKE_SYSTEM_NAME=Generic, CMAKE_ASM_COMPILER (the
# compiler driver, which also links), CMAKE_OBJCOPY and, for clang,
# CMAKE_ASM_FLAGS=--target=arm-none-eabi and CMAKE_EXE_LINKER_FLAGS=-fuse-ld=lld.
# Ninja and the Makefile generators work; Visual Studio's and Xcode's do not.
#
# STOCK_FIRMWARE is the stock update file; by default RP8000mk2v113.bin is
# looked for in this directory and in the one above it. The build checks its
# SHA-256 and writes <build>/RP8000mk2v113_midi-mod.bin. With Python 3 and
# qemu-system-arm, ctest runs the emulator test (test/).
#
# How: the patch is linked alone (src/midi_mod.ld); cmake/update_file.cmake
# checks where its hooks and code go, works out the byte that keeps the image's
# bytes summing to 0 mod 256 as in the stock file, and writes the stock file in
# pieces around them as assembly (.incbin); the second link (src/update_file.ld)
# joins the pieces, the hooks and the code, objcopy -O binary writes the update
# file, and the script checks it byte for byte against the stock file.
cmake_minimum_required(VERSION 3.20)
if(CMAKE_GENERATOR MATCHES "^(Visual Studio|Xcode)")
  message(FATAL_ERROR "The ${CMAKE_GENERATOR} generator builds with its own tools, not with the Arm toolchain. "
                      "Configure a new build directory with -G Ninja or a Makefile generator, or with a preset.")
endif()
project(RP8000mk2v113_midi_mod LANGUAGES ASM)

set(STOCK_SHA256 358140aa448d8f6bee4414fd455dd46b3107d282bb073d7455a4aa6ca4dbcd4a)
# The update file last tested on the turntable; the build says whether its
# output is the same.
set(TESTED_SHA256 60e7ac8049d84b6f6c682c4d3bcee41e7eef72f24a039e49a6ce087c0d72e0db)
set(OUTPUT_FILE "${CMAKE_CURRENT_BINARY_DIR}/RP8000mk2v113_midi-mod.bin")
set(CPU_FLAGS -mcpu=cortex-m0plus -mthumb)

# The stock update file. As a FILEPATH cache entry, a relative path given with
# -D is taken from the directory cmake runs in.
set(STOCK_FIRMWARE "" CACHE FILEPATH
    "The stock RP8000mk2v113.bin update file (empty: looked for here and in the directory above)")
set(stock "${STOCK_FIRMWARE}")
if(NOT stock)
  foreach(dir "${CMAKE_CURRENT_SOURCE_DIR}" "${CMAKE_CURRENT_SOURCE_DIR}/..")
    if(EXISTS "${dir}/RP8000mk2v113.bin")
      get_filename_component(stock "${dir}/RP8000mk2v113.bin" ABSOLUTE)
      break()
    endif()
  endforeach()
endif()
if(NOT stock OR NOT EXISTS "${stock}" OR IS_DIRECTORY "${stock}")
  message(FATAL_ERROR "Set STOCK_FIRMWARE to the stock RP8000mk2v113.bin update file.")
endif()
file(SHA256 "${stock}" sha)
if(NOT sha STREQUAL STOCK_SHA256)
  message(FATAL_ERROR "${stock} is not the stock RP8000mk2v113.bin (its SHA-256 is ${sha}).")
endif()
message(STATUS "Stock update file: ${stock}")

# CMake sets up CMAKE_EXE_LINKER_FLAGS (from a toolchain file's
# CMAKE_EXE_LINKER_FLAGS_INIT and from LDFLAGS) only for compiled languages such
# as C, not for a project in assembly alone.
if(NOT DEFINED CACHE{CMAKE_EXE_LINKER_FLAGS})
  string(STRIP "${CMAKE_EXE_LINKER_FLAGS_INIT} $ENV{LDFLAGS}" flags)
  set(CMAKE_EXE_LINKER_FLAGS "${flags}" CACHE STRING "Flags used by the linker")
endif()

# The toolchain has to assemble and link for the Cortex-M0+, which a host
# compiler does not.
set(target_flag "")
if(CMAKE_ASM_COMPILER_TARGET AND CMAKE_ASM_COMPILE_OPTIONS_TARGET)
  set(target_flag "${CMAKE_ASM_COMPILE_OPTIONS_TARGET}${CMAKE_ASM_COMPILER_TARGET}")
endif()
separate_arguments(asm_flags NATIVE_COMMAND "${CMAKE_ASM_FLAGS}")
separate_arguments(exe_linker_flags NATIVE_COMMAND "${CMAKE_EXE_LINKER_FLAGS}")
set(probe "${CMAKE_CURRENT_BINARY_DIR}/CMakeFiles/probe")
file(WRITE "${probe}.s" "        .syntax unified\n        .cpu cortex-m0plus\n        .thumb\n        .global _start\n_start: movs r0, #1\n")
execute_process(COMMAND "${CMAKE_ASM_COMPILER}" ${asm_flags} ${target_flag} ${CPU_FLAGS} ${exe_linker_flags} -nostdlib
                        "${probe}.s" -o "${probe}.elf"
                RESULT_VARIABLE result OUTPUT_VARIABLE log ERROR_VARIABLE log)
if(NOT result EQUAL 0)
  message(FATAL_ERROR "${CMAKE_ASM_COMPILER} does not assemble and link for the Cortex-M0+ with "
                      "CMAKE_ASM_FLAGS and CMAKE_EXE_LINKER_FLAGS as they are. Configure a new build "
                      "directory with a preset or a toolchain file from cmake/ (see CMakeLists.txt).\n${log}")
endif()
if(NOT CMAKE_OBJCOPY)
  message(FATAL_ERROR "No objcopy for the toolchain: set CMAKE_OBJCOPY.")
endif()

set(link_flags ${CPU_FLAGS} ${target_flag} -nostdlib)
set(src "${CMAKE_CURRENT_SOURCE_DIR}/src")

# The patch's code, used by both links.
add_library(patch OBJECT src/firmware.s src/midi_mod.s src/motor.s src/motor.c src/settings.s src/settings.c)
# The C is compiled by the toolchain's compiler driver as the assembly is, for the
# least code: GCC has -Oz from version 12 on.
set(least -Oz)
if(CMAKE_ASM_COMPILER_ID STREQUAL "GNU")
  execute_process(COMMAND "${CMAKE_ASM_COMPILER}" -dumpversion OUTPUT_VARIABLE version OUTPUT_STRIP_TRAILING_WHITESPACE)
  if(version VERSION_LESS 12)
    set(least -Os)
  endif()
endif()
set_source_files_properties(src/motor.c src/settings.c PROPERTIES LANGUAGE ASM
  COMPILE_OPTIONS "${least};-std=gnu11;-ffreestanding;-fno-builtin;-fomit-frame-pointer;-fno-jump-tables;-Wall;-Wextra")
target_compile_options(patch PRIVATE ${CPU_FLAGS})

# The patch alone, at its flash addresses.
add_executable(patch_elf $<TARGET_OBJECTS:patch>)
set_target_properties(patch_elf PROPERTIES OUTPUT_NAME midi_mod SUFFIX .elf LINKER_LANGUAGE ASM
                      LINK_DEPENDS "${src}/midi_mod.ld")
target_link_options(patch_elf PRIVATE ${link_flags} "-T${src}/midi_mod.ld")

set(script "${CMAKE_CURRENT_SOURCE_DIR}/cmake/update_file.cmake")
set(patch_hex "${CMAKE_CURRENT_BINARY_DIR}/patch.hex")
set(pieces "${CMAKE_CURRENT_BINARY_DIR}/update_file.s")
set(script_args -DSTOCK=${stock} -DPATCH_HEX=${patch_hex})
add_custom_command(
  OUTPUT "${pieces}" "${patch_hex}"
  COMMAND "${CMAKE_OBJCOPY}" -O ihex $<TARGET_FILE:patch_elf> "${patch_hex}"
  COMMAND "${CMAKE_COMMAND}" -DMODE=generate ${script_args} "-DOUT=${pieces}" -P "${script}"
  DEPENDS patch_elf "${script}" "${stock}"
  COMMENT "Placing the patch in the stock update file"
  VERBATIM)

# The whole update file: the stock file's pieces and the patch.
add_executable(update_elf "${pieces}" $<TARGET_OBJECTS:patch>)
set_target_properties(update_elf PROPERTIES OUTPUT_NAME RP8000mk2v113_midi-mod SUFFIX .elf LINKER_LANGUAGE ASM
                      LINK_DEPENDS "${src}/update_file.ld")
target_compile_options(update_elf PRIVATE ${CPU_FLAGS})
target_link_options(update_elf PRIVATE ${link_flags} "-T${src}/update_file.ld")

add_custom_command(
  OUTPUT "${OUTPUT_FILE}"
  COMMAND "${CMAKE_OBJCOPY}" -O binary $<TARGET_FILE:update_elf> "${OUTPUT_FILE}.tmp"
  COMMAND "${CMAKE_COMMAND}" -DMODE=verify ${script_args} "-DIN=${OUTPUT_FILE}.tmp" "-DOUT=${OUTPUT_FILE}"
          -DTESTED_SHA256=${TESTED_SHA256} -P "${script}"
  DEPENDS update_elf "${script}"
  COMMENT "Writing and checking RP8000mk2v113_midi-mod.bin"
  VERBATIM)
add_custom_target(update_file ALL DEPENDS "${OUTPUT_FILE}")

option(BUILD_TESTING "Build the emulator test (it also needs Python 3 and qemu-system-arm)" ON)
if(BUILD_TESTING)
  enable_testing()
  add_subdirectory(test)
endif()
