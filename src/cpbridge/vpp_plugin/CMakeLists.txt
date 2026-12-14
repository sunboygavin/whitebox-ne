# 外部编译 VPP 插件：需要 vpp-dev / libvppinfra-dev（与运行的 VPP 同版本，26.10）。
#   cmake -S src/cpbridge/vpp_plugin -B build/cpbridge && cmake --build build/cpbridge
#   cmake --install build/cpbridge   # 装到 /usr/lib/x86_64-linux-gnu/vpp_plugins
cmake_minimum_required(VERSION 3.10)
project(cpbridge-plugin C)
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/lib)
find_package(VPP REQUIRED)
include_directories(${CMAKE_CURRENT_SOURCE_DIR}/../include)
add_vpp_plugin(cpbridge
  SOURCES cpbridge.c probe.c icmpvrf.c
)
