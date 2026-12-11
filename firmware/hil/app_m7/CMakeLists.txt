# SPDX-License-Identifier: Apache-2.0

cmake_minimum_required(VERSION 3.20.0)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(bootlab_hil_m7)

target_sources(app PRIVATE src/main.c)

if(NOT DEFINED HIL_BUILD_VERSION)
    set(HIL_BUILD_VERSION "0.2.0-dev")
endif()

if(NOT DEFINED HIL_BUILD_ID)
    set(HIL_BUILD_ID "unknown")
endif()

target_compile_definitions(app PRIVATE
    HIL_APP_VERSION="${HIL_BUILD_VERSION}"
    HIL_BUILD_ID="${HIL_BUILD_ID}"
)
