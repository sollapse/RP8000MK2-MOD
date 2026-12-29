# Run by CMakeLists.txt in script mode (cmake -P), with
#   STOCK      the stock update file RP8000mk2v113.bin
#   PATCH_HEX  the patch-only link as Intel HEX: the hooks (see HOOKS below),
#              the functions in place of unused ones (see SPARE), and the patch
#              (code, then the checksum byte 0xFF)
# and either
#   MODE=generate OUT=<update_file.s>
#     checks the stock file and where the patch's parts go, works out the
#     checksum byte, and writes the assembly for the final link: the stock file
#     in pieces around the patch's sections (.incbin) and the checksum byte;
# or
#   MODE=verify IN=<objcopy output> OUT=<update file> [TESTED_SHA256=<sha>]
#     checks the update file of the final link byte for byte and renames it to
#     OUT; a file that fails is removed. With TESTED_SHA256, it also says whether
#     the file is the one tested on the turntable.
#
# The update file is a 0x30-byte header, then the 128 KiB flash image for
# address 0, whose bytes sum to 0 mod 256 (the last byte is the adjustment).
# The bootloader programs 0x4000-0x12FFF, the range the header gives.
cmake_minimum_required(VERSION 3.20)

set(STOCK_SHA256 358140aa448d8f6bee4414fd455dd46b3107d282bb073d7455a4aa6ca4dbcd4a)
set(HEAD 48)
set(IMAGE_SIZE 131072)
set(PROGRAMMED_START 16384)
set(PROGRAMMED_END 77824)
# The hooks: each one's address and the stock bytes it replaces, with a bl but
# for 0x53c8 and 0x5648, one instruction each, 0x428c and 0xb960 to 0xb970, words, and the last,
# two words of a table. The patch is the one other part of the patch-only link,
# and update_file.ld places the parts in address order.
set(HOOKS
  0x428c 1c0c0020   # .word 0x20000c1c, in 0x4204 (where the segments of the LEDs' rows are)
  0x42a2 fff7a5fffff799ff  # bl 0x41f0; bl 0x41dc (the LEDs' rows off), in 0x4294 (the rows, in the main loop)
  0x42ea 2b4b       # ldr r3, [pc, #0xac], in 0x4294 (where the next row begins)
  0x4a48 6c4a906c   # ldr r2, [pc, #0x1b0]; ldr r0, [r2, #0x48], in the LED update
  0x4c54 271c3137   # adds r7, r4, #0; adds r7, #0x31, in the LED update (where the display begins)
  0x53c8 3bd1       # bne 0x5442, in the LED update (the display modes after 6, which nothing sets)
  0x563c c3b21f2b   # uxtb r3, r0; cmp r3, #0x1f, in 0x55e8 (what goes to the pads' controller)
  0x5648 1f20       # movs r0, #0x1f (the highest level, in the controller's setup command), in 0x55e8
  0x5cca fcf7cbfc   # bl 0x2664 (a Platter Play note's period), in 0x5c64
  0x604a 9778224c   # ldrb r7, [r2, #2]; ldr r4, [pc, #0x88], in 0x5fd8 (the refresh of a pad)
  0x6076 fcf7f5fa   # bl 0x2664 (a dim color's red), in 0x5fd8
  0x6090 fcf7e8fa   # bl 0x2664 (its green), in 0x5fd8
  0x609e fcf7e1fa   # bl 0x2664 (its blue), in 0x5fd8
  0x61de fef77bfb   # bl 0x48d8 (the LED update), in the main loop
  0x61e6 05f083fe04f03ffe  # bl 0xbef0 (the button task); bl 0xae6c (the motor), in the main loop
  0x61f2 05f02dfa   # bl 0xb650 (the ADC task), in the main loop
  0x63c6 00f0e3f8   # bl 0x6590 (loads the settings), at power-on
  0x674e fbf791fa   # bl 0x1c74 (programs the flash memory), in 0x6674 (stores the settings)
  0x676c fbf782fa   # bl 0x1c74, there, for the second sector
  0x7812 354b364c   # ldr r3, [pc, #0xd4]; ldr r4, [pc, #0xd8], where 0x761c's report of the speed begins
  0x7840 fff776fe   # bl 0x7530 (note 3's Note On), in 0x761c's report of the speed
  0x89b4 fef7bafc   # bl 0x732c (the options menu's pads), in 0x894c
  0x8ea2 824c0190   # ldr r4, [pc, #0x208]; str r0, [sp, #4], in the MIDI packet dispatcher
  0x9dda 011c0028   # adds r1, r0, #0; cmp r0, #0, in 0x921e (the dial: whether the options menu is on)
  0xaf0a fff731ff   # bl 0xad70 (the brake), in the motor's routine 0xae6c
  0xaf10 fff77eff   # bl 0xae10 (the motor off), in 0xae6c
  0xaf60 01f094fc   # bl 0xc88c (the ramps of the brake time), in 0xae6c
  0xaf66 fff7effd   # bl 0xab48 (the regulation), in 0xae6c
  0xafec fff798fa   # bl 0xa520 (full drive by the Hall sensors), in 0xae6c
  0xb04c fff718fa   # bl 0xa480 (the first of the motor's phases), in 0xae6c
  0xb57a 2a4d211c   # ldr r5, [pc, #0xa8]; adds r1, r4, #0, in 0xb44c (the target speed in r4)
  0xb582 f7f76ff8   # bl 0x2664 (the target period), in 0xb44c
  0xb8be 9968274b   # ldr r1, [r3, #8]; ldr r3, [pc, #0x9c], in the strobe's 0xb890
  0xb8f8 9968194a   # ldr r1, [r3, #8]; ldr r2, [pc, #0x64], there
  0xb908 9968174a   # ldr r1, [r3, #8]; ldr r2, [pc, #0x5c], there
  0xb960 30750000   # .word 30000, 22222 (0xb968) and 12816 (0xb970), the strobe's rates, there
  0xb968 ce560000
  0xb970 10320000
  0xbd3a faf703fc   # bl 0x6544 (the settings of a new turntable), in 0xbba4
  0xbe00 0b4b9a64   # ldr r3, [pc, #0x2c]; str r2, [r3, #0x48], in 0xbdd4 (a Platter Play bend's end)
  0xbe90 9364134b   # str r3, [r2, #0x48]; ldr r3, [pc, #0x4c], in 0xbe34 (a bend up)
  0xbecc 9364044b   # str r3, [r2, #0x48]; ldr r3, [pc, #0x10], in 0xbe34 (a bend down)
  0xc180 fff7aef8   # bl 0xb2e0 (the brake ramp), in the button task at START/STOP
  0xc35a fff777f8   # bl 0xb44c, the 45 button
  0xc6b6 fef7c9fe   # bl 0xb44c, the 33 button
  0xc73c f5f792ff   # bl 0x2664 (the ramp's period), in 0xc708
  0xcbe6 f9f7cbfa   # bl 0x6180 (a countdown), in 0xcbc0, the timer's interrupt handler
  0xcdce fff733ff   # bl 0xcc38 (an edge of the encoder), in its interrupt handler 0xcd74
  0xcdfc fff71cff   # bl 0xcc38 (an edge of its other signal), in 0xcd74
  0x10a94 49b6000041b60000)  # .word 0xb649, 0xb641: the ADC task's handlers for the pitch fader's halves
# The places of functions that nothing in the firmware calls or points to, or
# only what the patch replaces (0x732c by the hook at 0x89b4, 0xb640, two
# functions, by the one at 0x10a94, and 0xf93c by the part at 0xf9a0), and that
# the patch does not call itself; and 0x5444, the part of the LED update for
# display modes that nothing sets, with 0x5554, constants that only it has read.
# Of each, its address (a multiple of 4) and its size. A part of the patch there
# replaces as many of its bytes as it has.
set(SPARE
  0x43e8 76
  0x5444 230
  0x5554 16
  0x6118 68
  0x6924 36
  0x6c1c 60
  0x6fc0 84
  0x732c 260
  0x7bb8 32
  0xb0e4 20
  0xb640 16
  0xd3a0 122
  0xd448 82
  0xd638 100
  0xd6c0 132
  0xd784 52
  0xd920 36
  0xd960 46
  0xdc24 82
  0xdfec 48
  0xe2ac 16
  0xe304 36
  0xe370 74
  0xe460 184
  0xe66c 56
  0xf078 24
  0xf0a8 164
  0xf7f4 156
  0xf8b4 136
  0xf93c 24
  0xf9a0 244)

function(fail)
  if(MODE STREQUAL "verify" AND IN)
    file(REMOVE "${IN}")
  endif()
  string(JOIN "" text ${ARGV})
  message(FATAL_ERROR "${text}")
endfunction()

function(hex out value)
  math(EXPR v "${value}" OUTPUT_FORMAT HEXADECIMAL)
  string(TOLOWER "${v}" v)
  set(${out} ${v} PARENT_SCOPE)
endfunction()

# Sum of the bytes in a hex string, mod 256.
function(hex_sum out hexstring)
  string(LENGTH "${hexstring}" len)
  set(sum 0)
  set(pos 0)
  while(pos LESS len)
    string(SUBSTRING "${hexstring}" ${pos} 4096 chunk)
    string(REGEX REPLACE "([0-9a-fA-F][0-9a-fA-F])" "+0x\\1" terms "${chunk}")
    math(EXPR sum "(${sum}${terms}) % 256")
    math(EXPR pos "${pos} + 4096")
  endwhile()
  set(${out} ${sum} PARENT_SCOPE)
endfunction()

# The sections written by objcopy -O ihex, as runs of contiguous bytes in
# address order: a list of <first address>:<bytes>, the address in decimal.
function(read_ihex file out)
  if(NOT EXISTS "${file}")
    fail("${file} is missing")
  endif()
  # NO_HEX_CONVERSION: without it, file(STRINGS) reads an Intel HEX file as the
  # binary it describes, whenever CMakeFiles/ exists in the working directory.
  file(STRINGS "${file}" records NO_HEX_CONVERSION)
  set(x "[0-9A-Fa-f]")
  set(base 0)
  set(address "")
  set(next -1)
  set(bytes "")
  set(runs "")
  foreach(record IN LISTS records)
    string(STRIP "${record}" record)
    if(record STREQUAL "")
      continue()
    endif()
    if(NOT record MATCHES "^:(${x}${x})(${x}${x}${x}${x})(${x}${x})(${x}*)${x}${x}$")
      fail("${file}: not an Intel HEX record: ${record}")
    endif()
    set(type ${CMAKE_MATCH_3})
    set(data ${CMAKE_MATCH_4})
    if(type STREQUAL "00")
      math(EXPR at "${base} + 0x${CMAKE_MATCH_2}")
      if(NOT at EQUAL next)
        if(NOT bytes STREQUAL "")
          list(APPEND runs "${address}:${bytes}")
        endif()
        set(address ${at})
        set(bytes "")
      endif()
      string(LENGTH "${data}" n)
      math(EXPR next "${at} + ${n} / 2")
      string(APPEND bytes "${data}")
    elseif(type STREQUAL "02")
      math(EXPR base "0x${data} << 4")
    elseif(type STREQUAL "04")
      math(EXPR base "0x${data} << 16")
    elseif(type STREQUAL "01")
      break()
    endif()
  endforeach()
  if(NOT bytes STREQUAL "")
    list(APPEND runs "${address}:${bytes}")
  endif()
  if(runs STREQUAL "")
    fail("${file}: no data")
  endif()
  list(SORT runs COMPARE NATURAL)
  string(TOLOWER "${runs}" runs)
  set(${out} "${runs}" PARENT_SCOPE)
endfunction()

foreach(var MODE STOCK PATCH_HEX OUT)
  if(NOT DEFINED ${var})
    fail("update_file.cmake needs -D${var}=")
  endif()
endforeach()

file(SIZE "${STOCK}" size)
file(SHA256 "${STOCK}" sha)
math(EXPR file_size "${HEAD} + ${IMAGE_SIZE}")
if(NOT size EQUAL file_size OR NOT sha STREQUAL STOCK_SHA256)
  fail("${STOCK} is not the stock RP8000mk2v113.bin")
endif()

# The parts of the patch-only link in address order: starts, ends, their bytes
# (the patch's without the checksum byte) and what each one is.
read_ihex("${PATCH_HEX}" runs)
set(starts "")
set(ends "")
set(news "")
set(kinds "")
set(old_bytes "")
set(new_bytes "")
set(patch "")
set(hooks_found 0)
set(end 0)
foreach(run IN LISTS runs)
  string(REGEX MATCH "^([0-9]+):([0-9a-f]+)$" ignored "${run}")
  set(at ${CMAKE_MATCH_1})
  set(bytes ${CMAKE_MATCH_2})
  string(LENGTH "${bytes}" n)
  math(EXPR run_size "${n} / 2")
  math(EXPR run_end "${at} + ${run_size}")
  hex(at_x ${at})
  if(at LESS end)
    fail("the patch-only link's parts at ${at_x} and before it overlap")
  endif()
  if(at LESS PROGRAMMED_START OR run_end GREATER PROGRAMMED_END)
    fail("the patch-only link puts ${run_size} bytes at ${at_x}, "
         "not inside 0x4000-0x12FFF, the range the update programs")
  endif()
  math(EXPR offset "${HEAD} + ${at}")
  file(READ "${STOCK}" old OFFSET ${offset} LIMIT ${run_size} HEX)
  list(FIND HOOKS ${at_x} i)
  list(FIND SPARE ${at_x} j)
  math(EXPR odd "${i} % 2")
  if(i GREATER_EQUAL 0 AND odd EQUAL 0)
    math(EXPR i "${i} + 1")
    list(GET HOOKS ${i} stock_bytes)
    if(NOT old STREQUAL stock_bytes)
      string(LENGTH "${stock_bytes}" n)
      math(EXPR n "${n} / 2")
      fail("the hook at ${at_x} is ${run_size} bytes over ${old}, not the ${n} stock bytes ${stock_bytes} "
           "that it replaces")
    endif()
    math(EXPR hooks_found "${hooks_found} + 1")
    list(APPEND kinds hook)
  elseif(j GREATER_EQUAL 0)
    math(EXPR j "${j} + 1")
    list(GET SPARE ${j} room)
    if(run_size GREATER room)
      fail("the patch-only link puts ${run_size} bytes at ${at_x}, a place of ${room} in SPARE")
    endif()
    list(APPEND kinds spare)
  else()
    if(NOT patch STREQUAL "")
      fail("the patch-only link has parts at ${patch_x} and ${at_x} at no address in HOOKS or SPARE: "
           "only one can be the patch")
    endif()
    set(patch ${at})
    set(patch_x ${at_x})
    set(patch_size ${run_size})
    set(patch_old "${old}")
    # The last byte is the checksum byte's placeholder, checked below.
    math(EXPR code_chars "2 * (${run_size} - 1)")
    string(SUBSTRING "${bytes}" ${code_chars} 2 placeholder)
    string(SUBSTRING "${bytes}" 0 ${code_chars} bytes)
    list(APPEND kinds patch)
  endif()
  list(APPEND starts ${at})
  list(APPEND ends ${run_end})
  list(APPEND news "${bytes}")
  string(APPEND old_bytes "${old}")
  string(APPEND new_bytes "${bytes}")
  set(end ${run_end})
endforeach()
list(LENGTH HOOKS n)
math(EXPR n "${n} / 2")
if(patch STREQUAL "")
  fail("the patch-only link has no part besides those in HOOKS and SPARE: no patch")
endif()
string(REPEAT "ff" ${patch_size} erased)
if(NOT patch_old STREQUAL erased)
  fail("the patch-only link's part at ${patch_x} (${patch_size} bytes) is at no address in HOOKS or SPARE, "
       "and as the patch it does not lie in erased flash")
endif()
if(NOT placeholder STREQUAL "ff")
  fail("the patch's last byte is not the checksum byte 0xFF from midi_mod.ld")
endif()
if(NOT hooks_found EQUAL n)
  fail("the patch-only link has ${hooks_found} of the ${n} hooks in HOOKS")
endif()
list(LENGTH starts parts)
math(EXPR last "${parts} - 1")

# The checksum byte replaces 0xFF; the image's sum stays 0 mod 256 when the new
# bytes sum to what the stock bytes there did.
hex_sum(old_sum "${old_bytes}")
hex_sum(new_sum "${new_bytes}")
math(EXPR checksum "((${old_sum} - ${new_sum}) % 256 + 256) % 256")
hex(checksum_x ${checksum})

if(MODE STREQUAL "generate")
  file(TO_CMAKE_PATH "${STOCK}" stock_path)
  if(stock_path MATCHES "[\"\n]")
    fail("the path of the stock file cannot be written in assembly: ${stock_path}")
  endif()
  set(text "@ Written by cmake/update_file.cmake for update_file.ld: the stock update file\n")
  string(APPEND text "@ in pieces around the patch's sections, and the checksum byte.\n")
  string(APPEND text "        .section .stock.header, \"a\", %progbits\n")
  string(APPEND text "        .incbin \"${stock_path}\", 0, ${HEAD}\n")
  # Piece i of the stock file ends where part i of the patch starts; the last
  # piece ends with the image.
  set(from 0)
  set(summary "")
  foreach(i RANGE ${parts})
    if(i LESS parts)
      list(GET starts ${i} to)
    else()
      set(to ${IMAGE_SIZE})
    endif()
    math(EXPR count "${to} - ${from}")
    if(count GREATER 0)
      math(EXPR offset "${HEAD} + ${from}")
      hex(offset ${offset})
      hex(count ${count})
      string(APPEND text "        .section .stock.${i}, \"a\", %progbits\n")
      string(APPEND text "        .incbin \"${stock_path}\", ${offset}, ${count}\n")
    endif()
    if(i LESS parts)
      list(GET ends ${i} from)
      list(GET kinds ${i} kind)
      hex(to_x ${to})
      list(APPEND summary "${kind} ${to_x}")
    endif()
  endforeach()
  string(APPEND text "        .section .checksum, \"a\", %progbits\n")
  string(APPEND text "        .byte   ${checksum_x}\n")
  file(WRITE "${OUT}" "${text}")
  string(JOIN ", " summary ${summary})
  message(STATUS "${summary} (${patch_size} bytes), checksum byte ${checksum_x}")

elseif(MODE STREQUAL "verify")
  if(NOT DEFINED IN)
    fail("update_file.cmake needs -DIN=")
  endif()
  file(SIZE "${IN}" size)
  if(NOT size EQUAL file_size)
    fail("${IN} is ${size} bytes, not ${file_size}")
  endif()
  file(READ "${STOCK}" stock_bytes HEX)
  file(READ "${IN}" new_file HEX)
  string(REGEX REPLACE "^0x" "" checksum_byte "${checksum_x}")
  string(LENGTH "${checksum_byte}" n)
  if(n EQUAL 1)
    set(checksum_byte "0${checksum_byte}")
  endif()
  # The stock file with each part of the patch in place.
  math(EXPR n "2 * ${HEAD}")
  string(SUBSTRING "${stock_bytes}" 0 ${n} expected)
  set(from 0)
  set(changed "")
  foreach(i RANGE ${last})
    list(GET starts ${i} to)
    list(GET ends ${i} to_end)
    list(GET news ${i} bytes)
    list(GET kinds ${i} kind)
    math(EXPR a "2 * (${HEAD} + ${from})")
    math(EXPR n "2 * (${to} - ${from})")
    string(SUBSTRING "${stock_bytes}" ${a} ${n} piece)
    string(APPEND expected "${piece}${bytes}")
    hex(to_x ${to})
    math(EXPR to_last "${to_end} - 1")
    hex(to_last ${to_last})
    if(kind STREQUAL "patch")
      string(APPEND expected "${checksum_byte}")
      list(APPEND changed "${to_x}-${to_last} (patch, checksum byte ${checksum_x})")
    else()
      list(APPEND changed "${to_x}-${to_last} (${kind})")
    endif()
    set(from ${to_end})
  endforeach()
  math(EXPR a "2 * (${HEAD} + ${from})")
  string(SUBSTRING "${stock_bytes}" ${a} -1 piece)
  string(APPEND expected "${piece}")
  if(NOT new_file STREQUAL expected)
    fail("${IN} is not the stock file with the patch in place")
  endif()
  math(EXPR n "2 * ${IMAGE_SIZE}")
  math(EXPR a "2 * ${HEAD}")
  string(SUBSTRING "${new_file}" ${a} ${n} image)
  hex_sum(sum "${image}")
  if(NOT sum EQUAL 0)
    fail("the image's bytes sum to ${sum} mod 256, not 0")
  endif()
  file(RENAME "${IN}" "${OUT}")
  file(SHA256 "${OUT}" sha)
  string(JOIN ", " changed ${changed})
  message(STATUS "${OUT}\n"
          "   changed: ${changed}; image bytes sum to 0 mod 256\n   sha256 ${sha}")
  if(DEFINED TESTED_SHA256 AND sha STREQUAL TESTED_SHA256)
    message(STATUS "The same bytes as the update file tested on the turntable.")
  elseif(DEFINED TESTED_SHA256)
    message(WARNING "This update file differs from the one tested on the turntable (sha256 ${TESTED_SHA256}): "
                    "the code was changed or a toolchain assembled it differently. Test it before relying on it.")
  endif()
else()
  fail("MODE is generate or verify")
endif()
