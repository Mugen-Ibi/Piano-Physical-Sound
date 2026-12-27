cmake_minimum_required(VERSION 3.24)
project(ContactEdges LANGUAGES CXX)
foreach(width IN ITEMS sse2 avx2)
  add_executable(edges_${width} edges.cpp
    "${CMAKE_BINARY_DIR}/base.cpp" "${CMAKE_BINARY_DIR}/first.cpp"
    "${CMAKE_BINARY_DIR}/mutant.cpp")
  set_target_properties(edges_${width} PROPERTIES
    INTERPROCEDURAL_OPTIMIZATION OFF UNITY_BUILD OFF
    MSVC_RUNTIME_LIBRARY MultiThreaded)
  target_include_directories(edges_${width} PRIVATE "${CMAKE_BINARY_DIR}" "${CMAKE_CURRENT_SOURCE_DIR}")
  target_compile_features(edges_${width} PRIVATE cxx_std_20)
  if(MSVC)
    target_compile_options(edges_${width} PRIVATE /W4 /utf-8 /EHsc /permissive- /fp:precise /GL- /O2)
    target_link_options(edges_${width} PRIVATE /OPT:NOICF /INCREMENTAL:NO)
    target_compile_options(edges_${width} PRIVATE $<$<STREQUAL:${width},avx2>:/arch:AVX2>)
  else()
    target_compile_options(edges_${width} PRIVATE -Wall -Wextra -fno-lto -fno-fast-math -ffp-contract=off -m${width})
    target_link_options(edges_${width} PRIVATE -fno-lto)
  endif()
endforeach()
