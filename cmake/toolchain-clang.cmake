# LLVM: clang (linking with ld.lld) and llvm-objcopy, from PATH or from
# LLVM_TOOLCHAIN_DIR, LLVM's bin directory (a -D option or an environment
# variable). -DCMAKE_ASM_COMPILER picks another clang, by a name on PATH
# (clang-18) or by its path; llvm-objcopy is then looked for with its version
# suffix (llvm-objcopy-18) and, for a path, next to it and where it really is
# (/usr/bin/clang-18 links to /usr/lib/llvm-18/bin/clang). -DCMAKE_OBJCOPY picks
# objcopy.
set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR arm)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

set(LLVM_TOOLCHAIN_DIR "$ENV{LLVM_TOOLCHAIN_DIR}" CACHE PATH "bin directory of LLVM (empty: PATH)")
# Only when none is given: CMake looks a given name up on PATH itself, while
# find_program would take it for a path relative to the current directory.
if(NOT CMAKE_ASM_COMPILER)
  find_program(CMAKE_ASM_COMPILER NAMES clang HINTS "${LLVM_TOOLCHAIN_DIR}" REQUIRED)
endif()

set(_llvm_dirs "${LLVM_TOOLCHAIN_DIR}")
if(IS_ABSOLUTE "${CMAKE_ASM_COMPILER}")
  get_filename_component(_llvm_dir "${CMAKE_ASM_COMPILER}" DIRECTORY)
  get_filename_component(_llvm_real "${CMAKE_ASM_COMPILER}" REALPATH)
  get_filename_component(_llvm_real "${_llvm_real}" DIRECTORY)
  list(APPEND _llvm_dirs "${_llvm_dir}" "${_llvm_real}")
endif()
get_filename_component(_llvm_name "${CMAKE_ASM_COMPILER}" NAME)
set(_llvm_objcopy "")
if(_llvm_name MATCHES "^clang(-[0-9]+)")
  set(_llvm_objcopy "llvm-objcopy${CMAKE_MATCH_1}")   # clang-18 -> llvm-objcopy-18
endif()
find_program(CMAKE_OBJCOPY NAMES ${_llvm_objcopy} llvm-objcopy HINTS ${_llvm_dirs} REQUIRED)

# -Qunused-arguments: CMake asks for dependency files (-MD), which clang does not
# write for assembly that is not preprocessed, and would warn about.
set(CMAKE_ASM_FLAGS_INIT "--target=arm-none-eabi -Qunused-arguments")
# The bare-metal driver links with GNU ld unless told otherwise.
set(CMAKE_EXE_LINKER_FLAGS_INIT "-fuse-ld=lld")
