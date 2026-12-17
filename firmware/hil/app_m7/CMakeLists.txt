# SPDX-License-Identifier: Apache-2.0

cmake_minimum_required(VERSION 3.20.0)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(bootlab_hil_m7)

target_sources(app PRIVATE src/main.c)

# Read image-scoped build metadata from the sysbuild cache, when present.
zephyr_get(HIL_BUILD_VERSION SYSBUILD LOCAL)
zephyr_get(HIL_BUILD_ID SYSBUILD LOCAL)

if(NOT DEFINED HIL_BUILD_VERSION)
    set(HIL_BUILD_VERSION "0.2.0-dev")
endif()

if(NOT DEFINED HIL_BUILD_ID)
    find_package(Git QUIET)
    if(Git_FOUND)
        execute_process(
            COMMAND ${GIT_EXECUTABLE} rev-parse --short=12 HEAD
            WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
            OUTPUT_VARIABLE HIL_BUILD_ID
            OUTPUT_STRIP_TRAILING_WHITESPACE
            ERROR_QUIET
        )
    endif()
endif()

if(NOT HIL_BUILD_ID)
    set(HIL_BUILD_ID "unknown")
endif()

target_compile_definitions(app PRIVATE
    HIL_APP_VERSION="${HIL_BUILD_VERSION}"
    HIL_BUILD_ID="${HIL_BUILD_ID}"
)
