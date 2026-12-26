cmake_minimum_required(VERSION 3.24)
project(AtelierResearch LANGUAGES CXX)
# Standalone numerical tools. Deliberately no install rules and no
# includes from here into the runtime, public API or application targets.
add_executable(coefficients parameters/coefficients.cpp)
target_compile_features(coefficients PRIVATE cxx_std_20)
target_include_directories(coefficients PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../engine")
set_target_properties(coefficients PROPERTIES CXX_EXTENSIONS OFF)
if(MSVC)
  target_compile_options(coefficients PRIVATE /utf-8 /permissive- /EHsc /W4 /fp:precise)
else()
  target_compile_options(coefficients PRIVATE -Wall -Wextra -Wpedantic -ffp-contract=off)
endif()
