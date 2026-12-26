cmake_minimum_required(VERSION 3.24)
project(AtelierResearch LANGUAGES CXX)
set(ATELIER_MODEL_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../engine" CACHE PATH
    "Path to the engine headers used by the instrument under study")
if(NOT EXISTS "${ATELIER_MODEL_DIR}/parameters/regulation.h")
  message(FATAL_ERROR "Expected engine/parameters headers at ATELIER_MODEL_DIR")
endif()
# Standalone numerical tools. Deliberately no install rules and no
# includes from here into the runtime, public API or application targets.
add_executable(coefficients parameters/coefficients.cpp)
add_executable(frame_trace EXCLUDE_FROM_ALL experiments/frame_trace.cpp
    "${ATELIER_MODEL_DIR}/acoustics/plate.cpp" "${ATELIER_MODEL_DIR}/acoustics/radiation.cpp")
add_executable(rigid_contact EXCLUDE_FROM_ALL experiments/material/rigid.cpp)
add_executable(hereditary EXCLUDE_FROM_ALL experiments/material/hereditary.cpp)
foreach(probe IN ITEMS coefficients frame_trace rigid_contact hereditary)
  target_compile_features(${probe} PRIVATE cxx_std_20)
  target_include_directories(${probe} PRIVATE "${ATELIER_MODEL_DIR}" "${ATELIER_MODEL_DIR}/include")
  set_target_properties(${probe} PROPERTIES CXX_EXTENSIONS OFF)
  if(MSVC)
    target_compile_options(${probe} PRIVATE /utf-8 /permissive- /EHsc /W4 /fp:precise)
  else()
    target_compile_options(${probe} PRIVATE -Wall -Wextra -Wpedantic -ffp-contract=off)
  endif()
endforeach()
