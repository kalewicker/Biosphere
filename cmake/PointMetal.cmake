# Xcode 26 ships the offline compiler as an optional toolchain component.
set(BIOSPHERE_METAL_BIN "" CACHE PATH "Directory containing metal and metallib")
if(BIOSPHERE_METAL_BIN)
  set(point_compiler "${BIOSPHERE_METAL_BIN}/metal")
  set(point_linker "${BIOSPHERE_METAL_BIN}/metallib")
else()
  set(point_compiler xcrun -sdk macosx metal)
  set(point_linker xcrun -sdk macosx metallib)
endif()
execute_process(COMMAND ${point_compiler} --version RESULT_VARIABLE point_status
                OUTPUT_VARIABLE point_banner ERROR_QUIET)
if(NOT point_status EQUAL 0)
  if(BIOSPHERE_METAL_BIN)
    message(FATAL_ERROR "Invalid BIOSPHERE_METAL_BIN")
  endif()
  message(WARNING "Metal compiler missing. Point worker unavailable. Set BIOSPHERE_METAL_BIN or install MetalToolchain.")
  return()
endif()
string(REGEX MATCH "metal version [0-9.]+" point_version "${point_banner}")
if(NOT point_version)
  message(FATAL_ERROR "Cannot determine Metal compiler version")
endif()
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS compute/metal/point_ops.json)
file(READ "${PROJECT_SOURCE_DIR}/compute/metal/point_ops.json" point_ops)
string(JSON point_kernel GET "${point_ops}" membrane)
string(JSON layout_kernel GET "${point_ops}" layout)
string(JSON gather_kernel GET "${point_ops}" gather)
string(JSON scatter_kernel GET "${point_ops}" scatter)
configure_file(cmake/point_ops.hpp.in point_ops.hpp @ONLY)
set(point_library "${PROJECT_BINARY_DIR}/point.metallib")
add_custom_command(OUTPUT "${point_library}"
  COMMAND ${point_compiler} "-fmodules-cache-path=${PROJECT_BINARY_DIR}/metal-cache"
          -fno-fast-math -ffp-contract=off -c "${PROJECT_SOURCE_DIR}/compute/metal/point.metal"
          -o "${PROJECT_BINARY_DIR}/point.air"
  COMMAND ${point_linker} "${PROJECT_BINARY_DIR}/point.air" -o "${point_library}"
  DEPENDS compute/metal/point.metal compute/metal/point_layout.h VERBATIM)
add_executable(biosphere-point-metal compute/metal/point.mm "${point_library}")
target_include_directories(biosphere-point-metal PRIVATE "${PROJECT_BINARY_DIR}")
set_target_properties(biosphere-point-metal PROPERTIES OBJCXX_STANDARD 20 OBJCXX_STANDARD_REQUIRED YES)
target_compile_options(biosphere-point-metal PRIVATE -fobjc-arc -Wall -Wextra -Werror)
target_link_libraries(biosphere-point-metal PRIVATE biosphere_core "-framework Foundation" "-framework Metal")
add_dependencies(biosphere biosphere-point-metal)
install(TARGETS biosphere-point-metal RUNTIME DESTINATION bin)
install(FILES "${point_library}" DESTINATION bin)
if(BUILD_TESTING AND Python3_Interpreter_FOUND)
  add_test(NAME point_metal COMMAND ${Python3_EXECUTABLE} -I -B
           ${PROJECT_SOURCE_DIR}/tests/contract/point_metal.py $<TARGET_FILE:biosphere>)
  add_test(NAME point_batch COMMAND ${Python3_EXECUTABLE} -I -B
           ${PROJECT_SOURCE_DIR}/tests/contract/point_batch.py $<TARGET_FILE:biosphere>)
  add_test(NAME point_learning_metal COMMAND ${Python3_EXECUTABLE} -I -B
           ${PROJECT_SOURCE_DIR}/tests/contract/neuro_learning.py $<TARGET_FILE:biosphere> metal)
  set_tests_properties(point_metal point_batch point_learning_metal PROPERTIES TIMEOUT 180 LABELS hardware)
endif()
