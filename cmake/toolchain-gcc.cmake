# GNU Arm toolchain: arm-none-eabi-gcc (with its as and ld) and
# arm-none-eabi-objcopy, from PATH or from ARM_TOOLCHAIN_DIR, the toolchain's
# bin directory (a -D option or an environment variable). -DCMAKE_ASM_COMPILER
# picks another gcc driver, by a name on PATH (arm-none-eabi-gcc-13.2.1) or by
# its path; objcopy is then looked for with its prefix and in its directory.
# -DCMAKE_OBJCOPY picks objcopy.
set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR arm)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

set(ARM_TOOLCHAIN_DIR "$ENV{ARM_TOOLCHAIN_DIR}" CACHE PATH "bin directory of the GNU Arm toolchain (empty: PATH)")
# Only when none is given: CMake looks a given name up on PATH itself, while
# find_program would take it for a path relative to the current directory.
if(NOT CMAKE_ASM_COMPILER)
  find_program(CMAKE_ASM_COMPILER NAMES arm-none-eabi-gcc HINTS "${ARM_TOOLCHAIN_DIR}" REQUIRED)
endif()

get_filename_component(_arm_dir "${CMAKE_ASM_COMPILER}" DIRECTORY)
get_filename_component(_arm_name "${CMAKE_ASM_COMPILER}" NAME)
set(_arm_objcopy "")
if(_arm_name MATCHES "^(.*)gcc")
  set(_arm_objcopy "${CMAKE_MATCH_1}objcopy")   # arm-none-eabi-gcc -> arm-none-eabi-objcopy
endif()
find_program(CMAKE_OBJCOPY NAMES ${_arm_objcopy} arm-none-eabi-objcopy HINTS "${ARM_TOOLCHAIN_DIR}" "${_arm_dir}" REQUIRED)
