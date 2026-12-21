# SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
#
# ADM 大气数据监控器 · CMake 合成演示
#
# This project is a deliberately small, offline C11 static library used to
# demonstrate TraceWeave's CMake project discovery. The eight core product
# translation units and the public header are byte-identical copies of
# examples/air-data-monitor. The extra sources, tests and presets in this
# directory exist only to exercise configure-dependent source selection.
#
# Configure only (no network, no external dependencies):
#   cmake --preset adm-core
#   cmake --preset adm-ext-diag
#   cmake --preset adm-with-tests

cmake_minimum_required(VERSION 3.25...4.3)

project(adm_air_data_monitor
    VERSION 1.0.0
    DESCRIPTION "ADM Air Data Monitor - CMake synthetic demo for TraceWeave project import"
    LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

option(ADM_ENABLE_EXT_DIAG
    "Build the optional extended diagnostic source (synthetic demo)" OFF)
option(ADM_BUILD_TESTS
    "Build the synthetic host smoke-test executable" OFF)

# The eight product translation units that are common to every configuration.
# No wildcard / GLOB is used: the source list is an explicit build input.
set(ADM_PRODUCT_SOURCES
    src/adm_alert.c
    src/adm_altitude.c
    src/adm_config.c
    src/adm_health.c
    src/adm_input.c
    src/adm_monitor.c
    src/adm_output.c
    src/adm_watchdog.c
)

# A public header is listed as a target source so CMake File API reports it as
# a non-compiled header of adm_core. It is not a translation unit.
set(ADM_PUBLIC_HEADERS
    include/adm.h
)

add_library(adm_core STATIC
    ${ADM_PRODUCT_SOURCES}
    ${ADM_PUBLIC_HEADERS}
)

target_include_directories(adm_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_compile_features(adm_core PUBLIC c_std_11)
set_target_properties(adm_core PROPERTIES
    C_STANDARD 11
    C_STANDARD_REQUIRED YES
    C_EXTENSIONS NO
    POSITION_INDEPENDENT_CODE ON
)
if(CMAKE_C_COMPILER_ID MATCHES "Clang|GNU")
    target_compile_options(adm_core PRIVATE -Wall -Wextra -Werror -pedantic)
endif()

# Optional extended diagnostic product source. It is only part of the build
# when ADM_ENABLE_EXT_DIAG is ON; the File API reply for adm-core therefore
# contains neither adm_ext_diag.c nor adm_ext_diag.h.
if(ADM_ENABLE_EXT_DIAG)
    target_sources(adm_core PRIVATE
        src/adm_ext_diag.c
        include/adm_ext_diag.h
    )
    target_compile_definitions(adm_core PUBLIC ADM_ENABLE_EXT_DIAG=1)
endif()

# Host-only synthetic smoke test. It links the production library but lives in
# tests/ and is a separate target; TraceWeave's default production scope must
# not count it as product evidence even when this target is configured.
if(ADM_BUILD_TESTS)
    enable_testing()
    add_executable(adm_tests tests/adm_cmake_smoke_test.c)
    target_link_libraries(adm_tests PRIVATE adm_core)
    target_compile_features(adm_tests PRIVATE c_std_11)
    set_target_properties(adm_tests PROPERTIES
        C_STANDARD 11
        C_STANDARD_REQUIRED YES
        C_EXTENSIONS NO
    )
    if(CMAKE_C_COMPILER_ID MATCHES "Clang|GNU")
        target_compile_options(adm_tests PRIVATE -Wall -Wextra -Werror -pedantic)
    endif()
    add_test(NAME adm_cmake_smoke COMMAND adm_tests)
endif()
