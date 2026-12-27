cmake_minimum_required(VERSION 3.24)
include("${CMAKE_CURRENT_SOURCE_DIR}/version.cmake")
if(CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR)
  project(AtelierEngine VERSION ${ATELIER_VERSION} LANGUAGES C CXX)
  set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
endif()
include(GNUInstallDirs)
include(CMakePackageConfigHelpers)
if(NOT CMAKE_SIZEOF_VOID_P EQUAL 8 OR NOT CMAKE_SYSTEM_PROCESSOR MATCHES "^(AMD64|amd64|x86_64|X86_64|x64)$")
  message(FATAL_ERROR "Atelier currently requires x86-64 (SSE2). AVX2 is selected at runtime.")
endif()

function(atelier_native target)
  target_compile_features(${target} PRIVATE cxx_std_20)
  target_include_directories(${target} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
  set_target_properties(${target} PROPERTIES CXX_EXTENSIONS OFF POSITION_INDEPENDENT_CODE ON
    CXX_VISIBILITY_PRESET hidden VISIBILITY_INLINES_HIDDEN ON)
  if(MSVC)
    target_compile_options(${target} PRIVATE /utf-8 /W4 /permissive- /EHsc /fp:precise)
  else()
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic -ffp-contract=off)
  endif()
endfunction()

# Compile the same equations in separate translation units. Construction
# selects the bank once. No AVX instructions in the baseline object.
add_library(atelier_wide OBJECT physics/strings.cpp physics/passive.cpp)
atelier_native(atelier_wide)
target_compile_definitions(atelier_wide PRIVATE ATELIER_WIDE)
if(MSVC)
  target_compile_options(atelier_wide PRIVATE /arch:AVX2)
else()
  target_compile_options(atelier_wide PRIVATE -mavx2)
endif()

add_library(atelier_core STATIC
  piano.cpp platform/cpu.cpp physics/strings.cpp
  acoustics/radiation.cpp acoustics/plate.cpp
  $<TARGET_OBJECTS:atelier_wide>)
add_library(Atelier::Core ALIAS atelier_core)
atelier_native(atelier_core)
set_target_properties(atelier_core PROPERTIES EXPORT_NAME Core)
target_include_directories(atelier_core PUBLIC
  "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>"
  "$<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>")
target_compile_features(atelier_core PUBLIC cxx_std_20)

# The C API targets have an identical surface. Static consumers also link the
# C++ runtime. Dynamic consumers need only a C toolchain.
function(atelier_c_api target type export_name)
  add_library(${target} ${type} api/atelier.cpp)
  atelier_native(${target})
  target_link_libraries(${target} PRIVATE atelier_core)
  target_compile_definitions(${target} PRIVATE ATELIER_VERSION_TEXT="${ATELIER_VERSION_TEXT}")
  target_include_directories(${target} INTERFACE
    "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>"
    "$<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>")
  set_target_properties(${target} PROPERTIES EXPORT_NAME ${export_name})
  add_library(Atelier::${export_name} ALIAS ${target})
endfunction()
atelier_c_api(atelier_static STATIC Static)
target_compile_definitions(atelier_static PUBLIC ATELIER_STATIC)
option(ATELIER_BUILD_SHARED "Build the shared C ABI" ON)
if(ATELIER_BUILD_SHARED)
  atelier_c_api(atelier_engine SHARED Engine)
  target_compile_definitions(atelier_engine PRIVATE ATELIER_BUILD_DLL)
  set_target_properties(atelier_engine PROPERTIES VERSION "${ATELIER_VERSION}" SOVERSION 1
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")
  install(TARGETS atelier_engine EXPORT AtelierTargets
    RUNTIME DESTINATION "${CMAKE_INSTALL_BINDIR}" COMPONENT SDK
    LIBRARY DESTINATION "${CMAKE_INSTALL_LIBDIR}" COMPONENT SDK
    ARCHIVE DESTINATION "${CMAKE_INSTALL_LIBDIR}" COMPONENT SDK)
endif()

set(package_dir "${CMAKE_INSTALL_LIBDIR}/cmake/Atelier")
install(TARGETS atelier_core atelier_static EXPORT AtelierTargets
  ARCHIVE DESTINATION "${CMAKE_INSTALL_LIBDIR}" COMPONENT SDK)
install(DIRECTORY include/ DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}" COMPONENT SDK)
install(EXPORT AtelierTargets NAMESPACE Atelier:: DESTINATION "${package_dir}" COMPONENT SDK)
configure_package_config_file(AtelierConfig.cmake.in "${CMAKE_CURRENT_BINARY_DIR}/AtelierConfig.cmake"
    INSTALL_DESTINATION "${package_dir}")
write_basic_package_version_file("${CMAKE_CURRENT_BINARY_DIR}/AtelierConfigVersion.cmake"
    VERSION "${ATELIER_VERSION}" COMPATIBILITY SameMinorVersion)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/AtelierConfig.cmake"
              "${CMAKE_CURRENT_BINARY_DIR}/AtelierConfigVersion.cmake"
  DESTINATION "${package_dir}" COMPONENT SDK)
