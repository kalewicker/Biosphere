# Standalone CPU executables for a host that supplies protocol-v1 job files.
find_package(Threads REQUIRED)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS protocols/study-v1.schema.json)
file(READ protocols/study-v1.schema.json STUDY_SCHEMA)
# MSVC limits individual string literals. Split between JSON lines.
string(REPLACE "\n" "\n)schema\"\nR\"schema(" STUDY_SCHEMA "${STUDY_SCHEMA}")
configure_file(cmake/schema.hpp.in schema.hpp @ONLY)
add_library(worker_core STATIC
  sdk/host/regional.cpp sdk/host/expression.cpp core/interactive.cpp
  core/identity/files.cpp core/recipe/compile.cpp io/storage/writer.cpp
  io/checkpoint/publication.cpp io/checkpoint/life.cpp io/checkpoint/field.cpp
  io/checkpoint/hypergraph.cpp engines/lattice/life.cpp engines/lattice/fork.cpp
  engines/field/field.cpp engines/hypergraph/hypergraph.cpp engines/hypergraph/rewrite.cpp
  compute/cpu/life.cpp compute/cpu/field.cpp compute/cpu/hypergraph.cpp)
target_include_directories(worker_core PUBLIC ${PROJECT_SOURCE_DIR} PRIVATE ${PROJECT_BINARY_DIR})
target_link_libraries(worker_core PUBLIC nlohmann_json::nlohmann_json PRIVATE yaml-cpp::yaml-cpp Threads::Threads)
if(WIN32)
  target_compile_definitions(worker_core PUBLIC NOMINMAX WIN32_LEAN_AND_MEAN _WIN32_WINNT=0x0A00)
  target_link_libraries(worker_core PUBLIC bcrypt psapi)
else()
  target_link_libraries(worker_core PRIVATE OpenSSL::Crypto)
endif()
if(MSVC)
  target_compile_options(worker_core PUBLIC /utf-8 /fp:strict /bigobj /MP3)
else()
  target_compile_options(worker_core PUBLIC -ffp-contract=off)
endif()
foreach(engine IN ITEMS life field hypergraph projection rule)
  add_executable(biosphere-${engine} apps/cli/${engine}_worker.cpp)
  target_link_libraries(biosphere-${engine} PRIVATE worker_core)
endforeach()
set_target_properties(biosphere-rule PROPERTIES OUTPUT_NAME biosphere-rules)
add_executable(biosphere-compile apps/cli/compile.cpp)
target_link_libraries(biosphere-compile PRIVATE worker_core)
add_executable(biosphere-neural engines/neural/worker.cpp)
target_link_libraries(biosphere-neural PRIVATE nlohmann_json::nlohmann_json)
add_executable(biosphere-trace apps/cli/trace.cpp compute/cpu/life.cpp
               compute/cpu/field.cpp compute/cpu/hypergraph.cpp)
target_compile_definitions(biosphere-trace PRIVATE BIOSPHERE_TRACE)
target_link_libraries(biosphere-trace PRIVATE worker_core)
install(TARGETS biosphere-life biosphere-field biosphere-hypergraph biosphere-compile
        biosphere-neural biosphere-rule biosphere-projection biosphere-trace
        RUNTIME DESTINATION bin COMPONENT Workers)
install(FILES examples/life.yaml examples/gray-scott.yaml examples/hypergraph.yaml
        DESTINATION share/biosphere/examples COMPONENT Workers)

option(BIOSPHERE_CAMPAIGN_CLI "Include the standalone native campaign coordinator" ${WIN32})
if(BIOSPHERE_CAMPAIGN_CLI)
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS compute/operations/catalog.json)
  file(READ compute/operations/catalog.json OPERATION_CATALOG)
  configure_file(cmake/operations.hpp.in operations.hpp @ONLY)
  add_executable(biosphere apps/cli/main.cpp core/placement.cpp engines/external/process.cpp
                 engines/external/live.cpp io/catalog/campaign.cpp io/catalog/catalog.cpp
                 io/catalog/segments.cpp io/catalog/instruments.cpp io/reports/summary.cpp
                 io/reports/table.cpp)
  target_include_directories(biosphere PRIVATE ${PROJECT_BINARY_DIR})
  target_compile_definitions(biosphere PRIVATE BIOSPHERE_CAMPAIGN_CLI BIOSPHERE_VERSION="${PROJECT_VERSION}-dev")
  target_link_libraries(biosphere PRIVATE worker_core)
  if(WIN32)
    target_sources(biosphere PRIVATE core/windows_process.cpp)
    target_link_libraries(biosphere PRIVATE ws2_32)
  endif()
  if(NOT BIOSPHERE_SYSTEM_DEPS)
    enable_language(C)
    set(sqlite_archive sqlite-autoconf-3550000.tar.gz)
    set(sqlite_url "https://sqlite.org/2026/${sqlite_archive}")
    if(BIOSPHERE_ARCHIVES)
      set(sqlite_url "${BIOSPHERE_ARCHIVES}/${sqlite_archive}")
      if(NOT EXISTS "${sqlite_url}")
        message(FATAL_ERROR "Missing offline dependency: ${sqlite_url}")
      endif()
    endif()
    FetchContent_Declare(sqlite
      URL "${sqlite_url}"
      URL_HASH SHA512=442141e24bd3b0eac045c876faaefede5033b2e8517aaf3bc66e57cf0b391c3688c891dd27756040a738892d759500a5f2effca45ed84c768ca0f768d4249867)
    FetchContent_MakeAvailable(sqlite)
    set(SQLite3_VERSION "3.55.0")
    add_library(worker_sqlite STATIC "${sqlite_SOURCE_DIR}/sqlite3.c")
    target_compile_definitions(worker_sqlite PRIVATE SQLITE_OMIT_LOAD_EXTENSION)
    # Expose only the header. The archive's VERSION file shadows <version>
    # on case-insensitive filesystems.
    configure_file("${sqlite_SOURCE_DIR}/sqlite3.h" sqlite-include/sqlite3.h COPYONLY)
    target_include_directories(worker_sqlite PUBLIC "${PROJECT_BINARY_DIR}/sqlite-include")
    target_link_libraries(biosphere PRIVATE worker_sqlite)
  else()
    find_package(SQLite3 3.38 REQUIRED)
    if(NOT TARGET SQLite3::SQLite3)
      add_library(SQLite3::SQLite3 ALIAS SQLite::SQLite3)
    endif()
    target_link_libraries(biosphere PRIVATE SQLite3::SQLite3)
  endif()
  if(BUILD_TESTING)
    add_executable(seed-square tests/fixtures/seed_square.cpp)
    target_link_libraries(seed-square PRIVATE nlohmann_json::nlohmann_json)
  endif()
  # Embed the selected configuration even for multi-config generators.
  set(worker_config "${CMAKE_BUILD_TYPE}")
  set(CMAKE_BUILD_TYPE "$<CONFIG>")
  configure_file(cmake/build-info.json.in worker-info.in @ONLY)
  set(CMAKE_BUILD_TYPE "${worker_config}")
  file(GENERATE OUTPUT "${PROJECT_BINARY_DIR}/$<CONFIG>/build-info.json"
       INPUT "${PROJECT_BINARY_DIR}/worker-info.in")
  install(FILES "${PROJECT_BINARY_DIR}/$<CONFIG>/build-info.json"
          DESTINATION share/biosphere COMPONENT Workers)
  install(FILES compute/operations/catalog.json
          DESTINATION share/biosphere/operations COMPONENT Workers)
  install(FILES examples/live/walk.yaml examples/live/stateful.yaml
          DESTINATION share/biosphere/examples/live COMPONENT Workers)
  install(PROGRAMS examples/live/walk.py examples/live/stateful.py
          DESTINATION share/biosphere/examples/live COMPONENT Workers)
  install(TARGETS biosphere RUNTIME DESTINATION bin COMPONENT Workers)
endif()
