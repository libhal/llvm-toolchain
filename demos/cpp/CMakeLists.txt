cmake_minimum_required(VERSION 3.40)

set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
set(CMAKE_COLOR_DIAGNOSTICS ON)

project(demo LANGUAGES CXX)

add_executable(demo main.cpp)

if(NOT ${CMAKE_CROSSCOMPILING})
  add_custom_target(run_demo ALL DEPENDS demo COMMAND demo)
endif(NOT ${CMAKE_CROSSCOMPILING})

add_custom_target(copy_compile_commands ALL
    COMMAND ${CMAKE_COMMAND} -E copy_if_different
        "${CMAKE_BINARY_DIR}/compile_commands.json"
        "${CMAKE_SOURCE_DIR}/compile_commands.json"
        || ${CMAKE_COMMAND} -E true
    COMMENT "Copying compile_commands.json to source directory"
)

# On a baremetal target, the demo's output goes to the host through
# semihosting, so link picolibc's semihosting startup code and library. The
# program then needs a debugger or an emulator to run.
if(CMAKE_SYSTEM_NAME STREQUAL "Generic")
  target_link_options(demo PRIVATE -nostartfiles -lcrt0-semihost -lsemihost)
endif()
