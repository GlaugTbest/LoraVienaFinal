# == DO NOT EDIT THE FOLLOWING LINES for the Raspberry Pi Pico VS Code Extension to work ==
if(WIN32)
    set(USERHOME $ENV{USERPROFILE})
else()
    set(USERHOME $ENV{HOME})
endif()
set(sdkVersion 2.2.0)
set(toolchainVersion 14_2_Rel1)
set(picotoolVersion 2.2.0-a4)
set(picoVscode ${USERHOME}/.pico-sdk/cmake/pico-vscode.cmake)
if (EXISTS ${picoVscode})
    include(${picoVscode})
endif()
# ====================================================================================
# Generated and adapted Pico SDK CMake project file

cmake_minimum_required(VERSION 3.13)

set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(WIN32)
    set(USERHOME $ENV{USERPROFILE})
else()
    set(USERHOME $ENV{HOME})
endif()

set(sdkVersion 2.2.0)
set(toolchainVersion 14_2_Rel1)
set(picotoolVersion 2.2.0-a4)
set(picoVscode ${USERHOME}/.pico-sdk/cmake/pico-vscode.cmake)
if (EXISTS ${picoVscode})
    include(${picoVscode})
endif()

set(PICO_BOARD pico_w CACHE STRING "Board type")
set(PICO_STACK_SIZE "0x4000")

include(pico_sdk_import.cmake)

project(loraDashboard C CXX ASM)

pico_sdk_init()

function(configure_lora_target target_name source_file uses_wifi)
    add_executable(${target_name} ${source_file})
    pico_set_program_name(${target_name} "${target_name}")
    pico_set_program_version(${target_name} "0.1")
    pico_enable_stdio_uart(${target_name} 0)
    pico_enable_stdio_usb(${target_name} 1)

    target_include_directories(${target_name} PRIVATE
        ${CMAKE_CURRENT_LIST_DIR}
        ${CMAKE_CURRENT_LIST_DIR}/firmware
    )

    target_link_libraries(${target_name}
        pico_stdlib
        hardware_spi
        hardware_gpio
    )

    if (${uses_wifi})
        target_link_libraries(${target_name}
            pico_cyw43_arch_lwip_threadsafe_background
        )
    endif()

    pico_add_extra_outputs(${target_name})
endfunction()

configure_lora_target(loraDashboard loraDashboard.c TRUE)
configure_lora_target(loraRx firmware/loraRx.c TRUE)
configure_lora_target(loraTx firmware/loraTx.c FALSE)
