cmake_minimum_required(VERSION 3.25)
project(Biosphere VERSION 0.1.0 LANGUAGES CXX)
option(BIOSPHERE_ANALYSIS_ONLY "Build only the standalone analysis SDK" OFF)
option(BIOSPHERE_WORKERS_ONLY "Build the standalone CPU worker package" OFF)
if(BIOSPHERE_WORKERS_ONLY AND (BIOSPHERE_ANALYSIS_ONLY OR BIOSPHERE_PROBE))
  message(FATAL_ERROR "Select the standalone CPU worker package alone")
endif()
if(NOT UNIX AND NOT (WIN32 AND (BIOSPHERE_ANALYSIS_ONLY OR BIOSPHERE_WORKERS_ONLY)))
  message(FATAL_ERROR "The initial external process adapter requires POSIX")
endif()
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(BIOSPHERE_PROBE "" CACHE STRING "Optional native device probe (metal, cuda, rocm)")
if(NOT BIOSPHERE_ANALYSIS_ONLY)
  include(CTest)
endif()
include(cmake/Dependencies.cmake)
if(BIOSPHERE_WORKERS_ONLY)
  include(cmake/Workers.cmake)
  return()
endif()
include(cmake/Analysis.cmake)
if(BIOSPHERE_ANALYSIS_ONLY)
  return()
endif()
include(cmake/Project.cmake)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS compute/operations/catalog.json)
file(READ compute/operations/catalog.json OPERATION_CATALOG)
configure_file(cmake/operations.hpp.in operations.hpp @ONLY)
install(FILES compute/operations/catalog.json DESTINATION share/biosphere/operations)
find_package(Threads REQUIRED)

add_library(biosphere_core sdk/host/regional.cpp sdk/host/expression.cpp engines/hypergraph/rewrite.cpp engines/vm/machine.cpp engines/neural/sparse.cpp engines/neural/circuit.cpp engines/neural/cable.cpp
            engines/coupled/transport.cpp engines/particle/system.cpp engines/recursive/arena.cpp compute/cpu/hypergraph.cpp engines/hypergraph/hypergraph.cpp io/checkpoint/hypergraph.cpp
            io/checkpoint/publication.cpp io/storage/writer.cpp
            compute/cpu/life.cpp engines/lattice/life.cpp engines/lattice/fork.cpp core/placement.cpp
            compute/cpu/field.cpp engines/field/field.cpp io/checkpoint/field.cpp io/checkpoint/life.cpp
            core/recipe/compile.cpp core/identity/files.cpp core/interactive.cpp
            engines/external/process.cpp engines/external/live.cpp io/catalog/campaign.cpp io/catalog/catalog.cpp io/catalog/segments.cpp io/catalog/instruments.cpp io/reports/summary.cpp io/reports/table.cpp)
target_include_directories(biosphere_core PUBLIC ${PROJECT_SOURCE_DIR} PRIVATE ${PROJECT_BINARY_DIR})
target_link_libraries(biosphere_core PUBLIC nlohmann_json::nlohmann_json
                      PRIVATE yaml-cpp::yaml-cpp SQLite3::SQLite3 OpenSSL::Crypto Threads::Threads)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS protocols/study-v1.schema.json)
file(READ protocols/study-v1.schema.json STUDY_SCHEMA)
configure_file(cmake/schema.hpp.in schema.hpp @ONLY)
add_executable(biosphere-trace apps/cli/trace.cpp compute/cpu/life.cpp
               compute/cpu/field.cpp compute/cpu/hypergraph.cpp)
target_compile_definitions(biosphere-trace PRIVATE BIOSPHERE_TRACE)
target_link_libraries(biosphere-trace PRIVATE biosphere_core)
add_executable(biosphere-life apps/cli/life_worker.cpp)
target_link_libraries(biosphere-life PRIVATE biosphere_core)
set_source_files_properties(engines/neural/sparse.cpp engines/neural/circuit.cpp engines/neural/cable.cpp compute/cpu/field.cpp PROPERTIES COMPILE_OPTIONS "-ffp-contract=off")
add_executable(biosphere-field apps/cli/field_worker.cpp)
target_link_libraries(biosphere-field PRIVATE biosphere_core)
add_executable(biosphere-hypergraph apps/cli/hypergraph_worker.cpp)
target_link_libraries(biosphere-hypergraph PRIVATE biosphere_core)
add_executable(biosphere-neural engines/neural/worker.cpp)
target_link_libraries(biosphere-neural PRIVATE nlohmann_json::nlohmann_json)
add_executable(biosphere-projection apps/cli/projection_worker.cpp)
target_link_libraries(biosphere-projection PRIVATE biosphere_core)
add_executable(biosphere-rules apps/cli/rule_worker.cpp)
target_link_libraries(biosphere-rules PRIVATE biosphere_core)
add_executable(biosphere apps/cli/main.cpp sdk/host/cli.cpp sdk/host/migrate.cpp)
foreach(asset IN ITEMS CMakeLists.txt rule.json local.yaml world.yaml engine/manifest.json engine/plugin.c engine/step.h
                       events/manifest.json events/engine.py events/project.json
                       events/recipe.json events/silence.json events/invalid.json
                       learning-project.json reservoir/manifest.json reservoir/model.py reservoir/study.json
                       observer/manifest.json observer/plugin.c
                       environment/field-project.json environment/field-recipe.json environment/field.json environment/field.py
                       environment/grid.json environment/grid.py
                       environment/project.json environment/recipe.json environment/mixed.json
                       environment/generated.json environment/generated-project.json environment/valve.json
                       environment/intake.json environment/reservoir.json environment/pump.json
                       environment/valve.py environment/intake.py environment/reservoir.py environment/pump.py)
  configure_file(sdk/templates/${asset} sdk-templates/${asset} COPYONLY)
endforeach()
add_dependencies(biosphere biosphere-trace)
install(TARGETS biosphere biosphere-trace biosphere-life biosphere-field biosphere-hypergraph biosphere-rules biosphere-neural biosphere-projection
        RUNTIME DESTINATION bin)
install(FILES examples/five-site-synthetic/manifest.json examples/five-site-synthetic/protocol.json
              examples/five-site-synthetic/calibration.json examples/five-site-synthetic/trace.json
        DESTINATION share/biosphere/examples/five-site-synthetic)
install(FILES examples/regional-life.yaml examples/regional-increments.yaml examples/increment-world.yaml
              examples/swap-middle.yaml examples/split-edge.yaml examples/ordered-world.yaml
              examples/vm-copy.json examples/vm-commit.json examples/sparse-neural.json examples/neuro-lif.json examples/neuro-reward.json examples/neuro-cable.json
              examples/recursive.json examples/construction.yaml examples/regulation.json examples/organization.yaml examples/life.yaml examples/gray-scott.yaml examples/hypergraph.yaml
              examples/acceptance/E01/study.yaml DESTINATION share/biosphere/examples)
install(PROGRAMS examples/live/walk.py examples/live/stateful.py DESTINATION share/biosphere/examples/live)
# The installed template root is sdk-templates, while the checkout uses sdk/templates.
file(READ examples/live/hybrid.json hybrid_project)
string(REPLACE "../../sdk/templates/" "../../sdk-templates/" hybrid_project "${hybrid_project}")
file(WRITE "${PROJECT_BINARY_DIR}/hybrid.json" "${hybrid_project}")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS examples/live/hybrid.json)
install(FILES examples/live/ports.json examples/live/hybrid-recipe.json "${PROJECT_BINARY_DIR}/hybrid.json"
        DESTINATION share/biosphere/examples/live)
install(FILES examples/live/walk.yaml examples/live/stateful.yaml DESTINATION share/biosphere/examples/live)
install(FILES docs/walkthroughs.md DESTINATION share/biosphere)
install(FILES sdk/include/biosphere.h DESTINATION include)
install(DIRECTORY sdk/templates/ DESTINATION share/biosphere/sdk-templates)
add_dependencies(biosphere biosphere-neural biosphere-projection biosphere-rules biosphere-hypergraph biosphere-life biosphere-field)
target_compile_definitions(biosphere PRIVATE BIOSPHERE_VERSION="${PROJECT_VERSION}-dev")
target_link_libraries(biosphere PRIVATE biosphere_core ${CMAKE_DL_LIBS})
add_executable(seed-square tests/fixtures/seed_square.cpp)
add_executable(gallery-degree examples/gallery/degree.cpp)
target_include_directories(gallery-degree PRIVATE ${PROJECT_SOURCE_DIR})
target_link_libraries(gallery-degree PRIVATE nlohmann_json::nlohmann_json)
add_dependencies(biosphere gallery-degree seed-square)
add_custom_target(family_smoke ALL
  COMMAND $<TARGET_FILE:biosphere> project families --run all --quiet
  DEPENDS biosphere
  COMMENT "Verifying twelve CPU substrate examples"
  VERBATIM)
install(TARGETS gallery-degree seed-square RUNTIME DESTINATION libexec/biosphere)
target_link_libraries(seed-square PRIVATE nlohmann_json::nlohmann_json)
foreach(target IN ITEMS biosphere biosphere-trace biosphere-neural biosphere-projection biosphere-rules biosphere-hypergraph biosphere-field biosphere-life biosphere_core seed-square gallery-degree)
  target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic -Werror)
endforeach()
if(BUILD_TESTING)
  add_executable(batch-life benchmarks/batch_life.cpp)
  target_link_libraries(batch-life PRIVATE biosphere_core)
  target_compile_options(batch-life PRIVATE -Wall -Wextra -Wpedantic -Werror)
  add_executable(biosphere-uneven benchmarks/uneven.cpp)
  target_link_libraries(biosphere-uneven PRIVATE biosphere_core Threads::Threads)
  target_compile_options(biosphere-uneven PRIVATE -Wall -Wextra -Wpedantic -Werror)
  add_executable(substrate-test tests/contract/substrates.cpp)
  target_link_libraries(substrate-test PRIVATE biosphere_core Threads::Threads)
  add_test(NAME sparse_neural_vm COMMAND substrate-test)
  add_executable(particle-test tests/contract/particle.cpp)
  target_link_libraries(particle-test PRIVATE biosphere_core)
  add_test(NAME particle_cpu COMMAND particle-test)
  add_executable(sparse-cpu tests/contract/sparse.cpp)
  target_link_libraries(sparse-cpu PRIVATE biosphere_core)
  add_test(NAME sparse_cpu COMMAND sparse-cpu)
  add_test(NAME sparse_threaded_cpu COMMAND sparse-cpu --threaded)
  add_executable(graph-view-test tests/contract/graph_view.cpp)
  target_link_libraries(graph-view-test PRIVATE biosphere_core)
  add_test(NAME graph_view COMMAND graph-view-test)
  add_executable(writer-test tests/contract/writer.cpp)
  target_link_libraries(writer-test PRIVATE biosphere_core)
  add_test(NAME writer_backpressure COMMAND writer-test ${PROJECT_BINARY_DIR})
  set_tests_properties(writer_backpressure PROPERTIES TIMEOUT 20)
  add_test(NAME version COMMAND biosphere version)
  set_tests_properties(version PROPERTIES PASS_REGULAR_EXPRESSION "Biosphere ${PROJECT_VERSION}-dev")
  add_test(NAME unknown_command COMMAND biosphere unknown)
  set_tests_properties(unknown_command PROPERTIES WILL_FAIL TRUE)
  find_package(Python3 3.10 QUIET COMPONENTS Interpreter)
  if(Python3_Interpreter_FOUND)
    add_executable(agent-kernel-test apps/cli/agent_worker.cpp tests/contract/agent_kernel.cpp)
    target_link_libraries(agent-kernel-test PRIVATE biosphere_core)
    add_test(NAME agent_kernel COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/agent.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:agent-kernel-test> host-test ${PROJECT_BINARY_DIR}/agent-host.json)
    add_executable(recursive-kernel-test apps/cli/recursive_worker.cpp tests/contract/recursive_kernel.cpp)
    target_link_libraries(recursive-kernel-test PRIVATE biosphere_core)
    add_test(NAME recursive_kernel COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/recursive_device.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:recursive-kernel-test> host-test ${PROJECT_BINARY_DIR}/recursive-host.json)
    add_executable(symbolic-kernel-test apps/cli/symbolic_worker.cpp tests/contract/symbolic_kernel.cpp)
    target_link_libraries(symbolic-kernel-test PRIVATE biosphere_core)
    add_test(NAME symbolic_kernel COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/symbolic_device.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:symbolic-kernel-test> host-test ${PROJECT_BINARY_DIR}/symbolic-host.json)
    add_executable(mesh-kernel-test apps/cli/mesh_worker.cpp tests/contract/mesh_kernel.cpp)
    target_link_libraries(mesh-kernel-test PRIVATE biosphere_core)
    add_test(NAME mesh_kernel COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/mesh_device.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:mesh-kernel-test> host-test ${PROJECT_BINARY_DIR}/mesh-host.json)
    add_test(NAME neuro_learning COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/neuro_learning.py $<TARGET_FILE:biosphere> cpu)
    add_test(NAME neuro_cable COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/neuro_cable.py $<TARGET_FILE:biosphere>)
    add_test(NAME neuro_circuit COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/neuro_circuit.py $<TARGET_FILE:biosphere>)
    add_executable(neural-kernel-test apps/cli/neural_worker.cpp tests/contract/neural_kernel.cpp)
    target_link_libraries(neural-kernel-test PRIVATE biosphere_core)
    add_test(NAME neural_kernel COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/neural.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:neural-kernel-test> host-test ${PROJECT_BINARY_DIR}/neural-host.json)
    add_executable(vm-kernel-test apps/cli/vm_worker.cpp tests/contract/vm_kernel.cpp)
    target_link_libraries(vm-kernel-test PRIVATE biosphere_core)
    add_test(NAME vm_kernel COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/vm.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:vm-kernel-test> host-test ${PROJECT_BINARY_DIR}/vm-host.json)
    add_executable(token-kernel-test apps/cli/token_worker.cpp tests/contract/token_kernel.cpp)
    target_link_libraries(token-kernel-test PRIVATE biosphere_core)
    add_test(NAME token_kernel COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/token_device.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:token-kernel-test> host-test ${PROJECT_BINARY_DIR}/token-host.json)
    add_test(NAME graph_cpu COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/graph.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:biosphere> cpu ${PROJECT_BINARY_DIR}/graph-cpu.json)
    add_test(NAME rule_workspace COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/workspace.py $<TARGET_FILE:biosphere>)
    set_tests_properties(rule_workspace PROPERTIES TIMEOUT 60)
    add_test(NAME static_tables COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/static_tables.py
             $<TARGET_FILE:biosphere>)
    add_test(NAME state_snapshots COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/state_snapshots.py
             $<TARGET_FILE:biosphere>)
    add_test(NAME random_domains COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/random_domains.py)
    add_test(NAME clock_queue COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/clock.py
             $<TARGET_FILE:biosphere>)
    add_test(NAME hardware_receipts COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/qualification.py $<TARGET_FILE:biosphere>)
    add_test(NAME installed_walkthroughs COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/walkthroughs.py $<TARGET_FILE_DIR:biosphere>)
    set_tests_properties(installed_walkthroughs PROPERTIES TIMEOUT 240)
    add_test(NAME offline_history COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/offline_history.py $<TARGET_FILE_DIR:biosphere>)
    set_tests_properties(offline_history PROPERTIES TIMEOUT 120)
    add_test(NAME clean_workflow COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/clean.py)
    add_test(NAME lint COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/lint.py)
    add_test(NAME bs008_recorded COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/bs008.py $<TARGET_FILE:biosphere>)
    add_test(NAME field_calibration COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/fixtures/field_calibration.py)
    add_test(NAME exchange_e02_cpu COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e02.py $<TARGET_FILE_DIR:biosphere> cpu)
    set_tests_properties(exchange_e02_cpu PROPERTIES TIMEOUT 180)
    if(BIOSPHERE_PROBE)
      add_test(NAME exchange_e02_${BIOSPHERE_PROBE} COMMAND ${Python3_EXECUTABLE}
               ${PROJECT_SOURCE_DIR}/tests/contract/e02.py $<TARGET_FILE_DIR:biosphere> cpu ${BIOSPHERE_PROBE})
      set_tests_properties(exchange_e02_${BIOSPHERE_PROBE} PROPERTIES TIMEOUT 300 LABELS hardware)
    endif()
    function(resource_test backend)
      set(target resource-writer-${backend})
      add_executable(${target} tests/contract/resource_writer.cpp)
      if(backend STREQUAL "cpu")
        target_link_libraries(${target} PRIVATE biosphere_core)
      else()
        configure_accelerator(${target} hypergraph)
      endif()
      add_test(NAME resource_envelope_${backend} COMMAND ${Python3_EXECUTABLE}
               ${PROJECT_SOURCE_DIR}/benchmarks/resource_envelope.py
               $<TARGET_FILE_DIR:biosphere> ${backend} ${PROJECT_BINARY_DIR}/resource-${backend}.json)
      set_tests_properties(resource_envelope_${backend} PROPERTIES TIMEOUT 120)
      if(NOT backend STREQUAL "cpu")
        set_tests_properties(resource_envelope_${backend} PROPERTIES LABELS hardware)
      endif()
    endfunction()
    resource_test(cpu)
    add_test(NAME publication_recovery COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/publication_recovery.py $<TARGET_FILE_DIR:biosphere>)
    set_tests_properties(publication_recovery PROPERTIES TIMEOUT 90)
    add_executable(e03-writer tests/contract/e03_writer.cpp)
    target_link_libraries(e03-writer PRIVATE biosphere_core)
    add_test(NAME environment_recovery COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/environment_recovery.py $<TARGET_FILE:biosphere>)
    set_tests_properties(environment_recovery PROPERTIES TIMEOUT 120)
    add_test(NAME campaign_design COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/design.py $<TARGET_FILE:biosphere>)
    add_test(NAME curiosity_search COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/curiosity.py $<TARGET_FILE:biosphere>)
    add_test(NAME search_algorithms COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/search.py $<TARGET_FILE:biosphere>)
    add_test(NAME project_controller COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/controller.py $<TARGET_FILE:biosphere>)
    add_test(NAME regime_evaluator COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/evaluator.py $<TARGET_FILE:biosphere>)
    add_test(NAME innovation COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/innovation.py $<TARGET_FILE:biosphere>)
    add_test(NAME dynamics COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/dynamics.py $<TARGET_FILE:biosphere>)
    add_test(NAME information COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/information.py $<TARGET_FILE:biosphere>)
    add_test(NAME standalone_analysis COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/standalone_analysis.py $<TARGET_FILE:biosphere>)
    add_test(NAME instruments_cpu COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/instruments.py $<TARGET_FILE:biosphere> cpu)
    if(BIOSPHERE_PROBE STREQUAL "metal")
      add_test(NAME instruments_metal COMMAND ${Python3_EXECUTABLE} -I -B
               ${PROJECT_SOURCE_DIR}/tests/contract/instruments.py $<TARGET_FILE:biosphere> metal)
      set_tests_properties(instruments_metal PROPERTIES TIMEOUT 120 LABELS hardware)
    endif()
    add_test(NAME indexed_segments COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/segments.py $<TARGET_FILE:biosphere>)
    add_test(NAME atomic_recovery COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/atomic_recovery.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:e03-writer>)
    set_tests_properties(atomic_recovery PROPERTIES TIMEOUT 120)
    add_test(NAME checkpoint_grids COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/checkpoint_grids.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:e03-writer>)
    set_tests_properties(checkpoint_grids PROPERTIES TIMEOUT 120)
    add_test(NAME checkpoint_e03 COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e03.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:e03-writer> ${PROJECT_BINARY_DIR}/checkpoint-e03.json)
    add_test(NAME sys27_cost COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/sys27_cost.py)
    add_test(NAME e13_comparison COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/e13_comparison.py)
    foreach(backend IN ITEMS cpu ${BIOSPHERE_PROBE})
      add_test(NAME release_e13_${backend} COMMAND ${Python3_EXECUTABLE}
               -I -B ${PROJECT_SOURCE_DIR}/tests/contract/e13.py ${PROJECT_BINARY_DIR} ${backend})
      set_tests_properties(release_e13_${backend} PROPERTIES TIMEOUT 180)
      if(NOT backend STREQUAL "cpu")
        set_tests_properties(release_e13_${backend} PROPERTIES LABELS hardware)
      endif()
    endforeach()
    foreach(backend IN ITEMS cpu ${BIOSPHERE_PROBE})
      add_test(NAME regional_laws_${backend} COMMAND ${Python3_EXECUTABLE} -I -B
               ${PROJECT_SOURCE_DIR}/tests/contract/regional.py $<TARGET_FILE:biosphere> ${backend})
      set_tests_properties(regional_laws_${backend} PROPERTIES TIMEOUT 120)
      if(NOT backend STREQUAL "cpu")
        set_tests_properties(regional_laws_${backend} PROPERTIES LABELS hardware)
      endif()
      add_test(NAME dynamic_laws_${backend} COMMAND ${Python3_EXECUTABLE} -I -B
               ${PROJECT_SOURCE_DIR}/tests/contract/laws.py $<TARGET_FILE:biosphere> ${backend})
      set_tests_properties(dynamic_laws_${backend} PROPERTIES TIMEOUT 120)
      if(NOT backend STREQUAL "cpu")
        set_tests_properties(dynamic_laws_${backend} PROPERTIES LABELS hardware)
      endif()
      add_test(NAME portable_expressions_matrix_${backend} COMMAND ${Python3_EXECUTABLE} -I -B
               ${PROJECT_SOURCE_DIR}/tests/contract/instructions.py $<TARGET_FILE:biosphere>
               ${backend} ${PROJECT_BINARY_DIR}/rul09-${backend}.json
               ${PROJECT_SOURCE_DIR}/benchmarks/receipts/rul09-cpu-arm64.json)
      set_tests_properties(portable_expressions_matrix_${backend} PROPERTIES TIMEOUT 180)
      add_test(NAME portable_expressions_${backend} COMMAND ${Python3_EXECUTABLE} -I -B
               ${PROJECT_SOURCE_DIR}/tests/contract/expressions.py $<TARGET_FILE:biosphere>
               ${backend} ${PROJECT_BINARY_DIR}/rul02-${backend}.json)
      set_tests_properties(portable_expressions_${backend} PROPERTIES TIMEOUT 120)
      if(NOT backend STREQUAL "cpu")
        set_tests_properties(portable_expressions_${backend} portable_expressions_matrix_${backend}
                             PROPERTIES LABELS hardware)
      endif()
    endforeach()
    add_test(NAME sdk_e12_cpu COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e12.py $<TARGET_FILE:biosphere> cpu
             ${PROJECT_BINARY_DIR}/e12-cpu.json)
    set_tests_properties(sdk_e12_cpu PROPERTIES TIMEOUT 120)
    if(BIOSPHERE_PROBE)
      add_test(NAME sdk_e12_${BIOSPHERE_PROBE} COMMAND ${Python3_EXECUTABLE}
               ${PROJECT_SOURCE_DIR}/tests/contract/e12.py $<TARGET_FILE:biosphere>
               ${BIOSPHERE_PROBE} ${PROJECT_BINARY_DIR}/e12-${BIOSPHERE_PROBE}.json)
      set_tests_properties(sdk_e12_${BIOSPHERE_PROBE} PROPERTIES TIMEOUT 120 LABELS hardware)
    endif()
    add_test(NAME campaign_budget COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/campaign_budget.py $<TARGET_FILE:biosphere>)
    add_test(NAME distributed_policy COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/distributed_policy.py $<TARGET_FILE:biosphere>)
    add_test(NAME distributed_e11_cpu COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e11.py $<TARGET_FILE_DIR:biosphere> cpu)
    set_tests_properties(distributed_e11_cpu PROPERTIES TIMEOUT 120)
    if(BIOSPHERE_PROBE)
      add_test(NAME distributed_e11_${BIOSPHERE_PROBE} COMMAND ${Python3_EXECUTABLE}
               ${PROJECT_SOURCE_DIR}/tests/contract/e11.py $<TARGET_FILE_DIR:biosphere> ${BIOSPHERE_PROBE})
      set_tests_properties(distributed_e11_${BIOSPHERE_PROBE} PROPERTIES TIMEOUT 120 LABELS hardware)
    endif()
    add_test(NAME model_projection COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/projection.py $<TARGET_FILE:biosphere>)
    add_test(NAME causal_evidence COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/causal_evidence.py $<TARGET_FILE:biosphere>)
    add_test(NAME competing_identities COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/identity.py $<TARGET_FILE:biosphere>)
    add_test(NAME specimens_e10 COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e10.py $<TARGET_FILE_DIR:biosphere>)
    set_tests_properties(specimens_e10 PROPERTIES TIMEOUT 60)
    add_test(NAME mind_development COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/development.py $<TARGET_FILE:biosphere>)
    add_test(NAME delayed_learning COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/learning.py $<TARGET_FILE:biosphere>)
    add_test(NAME neural_e09 COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e09.py $<TARGET_FILE:biosphere-neural>)
    set_tests_properties(neural_e09 PROPERTIES TIMEOUT 120)
    add_test(NAME token_batches COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/tokens.py $<TARGET_FILE:biosphere>)
    add_test(NAME collective_transfer COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/collective.py $<TARGET_FILE:biosphere>)
    add_test(NAME ecology_audit COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/ecology.py $<TARGET_FILE:biosphere>)
    add_test(NAME population_history COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/population.py $<TARGET_FILE:biosphere>)
    add_test(NAME agent_selection COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/selection.py $<TARGET_FILE:biosphere>)
    add_test(NAME inheritance COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/inheritance.py $<TARGET_FILE:biosphere>)
    add_test(NAME genome_variation COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/genomes.py $<TARGET_FILE:biosphere>)
    add_test(NAME agent_phases COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/agents.py $<TARGET_FILE:biosphere>)
    add_test(NAME resource_panel COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/resource_panel.py $<TARGET_FILE:biosphere>)
    set_tests_properties(resource_panel PROPERTIES TIMEOUT 120)
    add_test(NAME coupled_e08 COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e08.py)
    set_tests_properties(coupled_e08 PROPERTIES TIMEOUT 60)
    add_test(NAME portable_templates COMMAND ${Python3_EXECUTABLE} -I -B
        ${PROJECT_SOURCE_DIR}/tests/contract/portable.py $<TARGET_FILE:biosphere>)
    add_test(NAME research_templates COMMAND ${Python3_EXECUTABLE} -I -B
        ${PROJECT_SOURCE_DIR}/tests/contract/research_templates.py $<TARGET_FILE:biosphere>)
    add_test(NAME discovery_e07 COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e07.py $<TARGET_FILE:biosphere-rules>)
    set_tests_properties(discovery_e07 PROPERTIES TIMEOUT 180)
    add_test(NAME observe_e06_cpu COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e06.py $<TARGET_FILE:biosphere> cpu)
    set_tests_properties(observe_e06_cpu PROPERTIES TIMEOUT 180)
    if(BIOSPHERE_PROBE)
      add_test(NAME observe_e06_${BIOSPHERE_PROBE} COMMAND ${Python3_EXECUTABLE}
               ${PROJECT_SOURCE_DIR}/tests/contract/e06.py $<TARGET_FILE:biosphere> ${BIOSPHERE_PROBE})
      set_tests_properties(observe_e06_${BIOSPHERE_PROBE} PROPERTIES TIMEOUT 180 LABELS hardware)
    endif()
    add_test(NAME regions_cpu COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/regions.py $<TARGET_FILE:biosphere>)
    set_tests_properties(regions_cpu PROPERTIES TIMEOUT 90)
    add_test(NAME fork_e05_cpu COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e05.py $<TARGET_FILE:biosphere> cpu)
    if(BIOSPHERE_PROBE)
      add_test(NAME regions_${BIOSPHERE_PROBE} COMMAND ${Python3_EXECUTABLE} -I -B
               ${PROJECT_SOURCE_DIR}/tests/contract/regions.py $<TARGET_FILE:biosphere> ${BIOSPHERE_PROBE})
      set_tests_properties(regions_${BIOSPHERE_PROBE} PROPERTIES LABELS hardware TIMEOUT 180)
      add_test(NAME fork_e05_${BIOSPHERE_PROBE} COMMAND ${Python3_EXECUTABLE}
               ${PROJECT_SOURCE_DIR}/tests/contract/e05.py $<TARGET_FILE:biosphere> ${BIOSPHERE_PROBE})
      set_tests_properties(fork_e05_${BIOSPHERE_PROBE} PROPERTIES TIMEOUT 180 LABELS hardware)
    endif()
    add_test(NAME preview_ring COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/preview_ring.py)
    add_test(NAME slow_preview COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/slow_preview.py $<TARGET_FILE:biosphere>)
    set_tests_properties(slow_preview PROPERTIES TIMEOUT 90)
    add_test(NAME viewer_e04 COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/e04.py $<TARGET_FILE:biosphere>
             ${PROJECT_BINARY_DIR}/viewer-e04.json)
    set_tests_properties(viewer_e04 PROPERTIES TIMEOUT 90)
    add_test(NAME ordered_rewrites COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/rewrites.py $<TARGET_FILE:biosphere>)
    set_tests_properties(ordered_rewrites PROPERTIES TIMEOUT 90)
    add_test(NAME hypergraph_cpu COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/hypergraph.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:biosphere-hypergraph> cpu ${PROJECT_BINARY_DIR}/hypergraph-cpu.json)
    add_test(NAME learner_plugin COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/learner.py $<TARGET_FILE:biosphere>)
    add_test(NAME mesh_cpu COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/mesh.py $<TARGET_FILE:biosphere>)
    add_test(NAME symbolic_reducer COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/symbolic.py $<TARGET_FILE:biosphere>)
    set_tests_properties(symbolic_reducer PROPERTIES TIMEOUT 90)
    add_test(NAME recursive_arena COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/recursive.py $<TARGET_FILE:biosphere>)
    add_test(NAME cadence_benchmark COMMAND ${Python3_EXECUTABLE} -B
             ${PROJECT_SOURCE_DIR}/tests/contract/cadence_benchmark.py $<TARGET_FILE_DIR:biosphere>)
    add_test(NAME batch_benchmark COMMAND ${Python3_EXECUTABLE} -B
             ${PROJECT_SOURCE_DIR}/tests/contract/batch_benchmark.py $<TARGET_FILE_DIR:biosphere>)
    add_test(NAME growth_benchmark COMMAND ${Python3_EXECUTABLE} -B
             ${PROJECT_SOURCE_DIR}/tests/contract/growth_benchmark.py $<TARGET_FILE:biosphere>)
    add_test(NAME grid_benchmark COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/grid_benchmark.py $<TARGET_FILE_DIR:biosphere>)
    add_test(NAME field_cpu COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/field.py $<TARGET_FILE:biosphere>
             $<TARGET_FILE:biosphere-field> cpu ${PROJECT_BINARY_DIR}/field-cpu.json)
    add_test(NAME storage_pressure COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/pressure.py $<TARGET_FILE:biosphere>)
    set_tests_properties(storage_pressure PROPERTIES TIMEOUT 90)
    add_test(NAME power COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/power.py $<TARGET_FILE:biosphere>)
    set_tests_properties(power PROPERTIES TIMEOUT 240)
    add_test(NAME coexistence_s05 COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/coexistence.py)
    add_test(NAME exchange_s04 COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/exchange.py)
    add_test(NAME compartments_s03 COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/compartments.py)
    add_test(NAME transport_s02 COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/transport.py)
    add_test(NAME scaling_s01 COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/scaling.py)
    add_test(NAME chemistry COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/chemistry.py $<TARGET_FILE:biosphere>)
    set_tests_properties(chemistry PROPERTIES TIMEOUT 120)
    add_test(NAME combination COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/combination.py $<TARGET_FILE:biosphere>)
    set_tests_properties(combination PROPERTIES TIMEOUT 120)
    add_test(NAME autopsy COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/autopsy.py $<TARGET_FILE:biosphere>)
    set_tests_properties(autopsy PROPERTIES TIMEOUT 120)
    add_test(NAME assembler COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/assembler.py $<TARGET_FILE:biosphere>)
    add_test(NAME complexity COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/complexity.py $<TARGET_FILE:biosphere>)
    add_test(NAME event_recording COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/event_recording.py $<TARGET_FILE:biosphere>)
    add_test(NAME lineage COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/lineage.py $<TARGET_FILE:biosphere>)
    add_test(NAME causal_baseline COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/benchmarks/baseline.py $<TARGET_FILE_DIR:biosphere>)
    set_tests_properties(causal_baseline PROPERTIES TIMEOUT 180)
    add_test(NAME regulation COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/regulation.py $<TARGET_FILE:biosphere>)
    add_test(NAME organization COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/organization.py $<TARGET_FILE:biosphere>)
    add_test(NAME object_attribution COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/object_attribution.py $<TARGET_FILE:biosphere>)
    add_test(NAME attribution COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/attribution.py $<TARGET_FILE:biosphere>)
    add_test(NAME provenance COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/provenance.py $<TARGET_FILE:biosphere>)
    add_test(NAME portfolio COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/portfolio.py $<TARGET_FILE:biosphere>)
    set_tests_properties(portfolio PROPERTIES TIMEOUT 240)
    add_test(NAME allocation COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/allocation.py $<TARGET_FILE:biosphere>)
    set_tests_properties(allocation PROPERTIES TIMEOUT 240)
    add_test(NAME sequential COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/sequential.py $<TARGET_FILE:biosphere>)
    set_tests_properties(sequential PROPERTIES TIMEOUT 240)
    add_test(NAME calibration COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/calibration.py $<TARGET_FILE:biosphere>)
    set_tests_properties(calibration PROPERTIES TIMEOUT 240)
    add_test(NAME factorial COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/factorial.py $<TARGET_FILE:biosphere>)
    set_tests_properties(factorial PROPERTIES TIMEOUT 240)
    add_test(NAME replication COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/replication.py $<TARGET_FILE:biosphere>)
    set_tests_properties(replication PROPERTIES TIMEOUT 180)
    add_test(NAME paired_interventions COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/paired.py $<TARGET_FILE:biosphere>)
    set_tests_properties(paired_interventions PROPERTIES TIMEOUT 90)
    add_test(NAME environment_fork COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/environment_fork.py $<TARGET_FILE:biosphere>)
    set_tests_properties(environment_fork PROPERTIES TIMEOUT 120)
    add_test(NAME dynamic_subworlds COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/subworlds.py $<TARGET_FILE:biosphere>)
    set_tests_properties(dynamic_subworlds PROPERTIES TIMEOUT 90)
    add_test(NAME open_environment COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/open_environment.py $<TARGET_FILE:biosphere>)
    set_tests_properties(open_environment PROPERTIES TIMEOUT 120)
    add_test(NAME mixed_dynamics COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/mixed.py $<TARGET_FILE:biosphere>)
    add_test(NAME generated_laws COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/generated_laws.py $<TARGET_FILE:biosphere>)
    set_tests_properties(generated_laws mixed_dynamics PROPERTIES TIMEOUT 120)
    add_test(NAME environment COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/environment.py $<TARGET_FILE:biosphere>)
    set_tests_properties(environment PROPERTIES TIMEOUT 120)
    add_test(NAME composition COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/composition.py $<TARGET_FILE:biosphere>)
    set_tests_properties(composition PROPERTIES TIMEOUT 90)
    add_test(NAME family_catalog COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/families.py $<TARGET_FILE:biosphere>)
    add_test(NAME family_memory COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/family_memory.py)
    add_test(NAME event_provider COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/event_provider.py $<TARGET_FILE:biosphere>)
    add_test(NAME plugin_project COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/plugin_project.py $<TARGET_FILE:biosphere>)
    set_tests_properties(plugin_project PROPERTIES TIMEOUT 90)
    add_test(NAME supplemental_register COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/scripts/supplemental.py)
    add_test(NAME process_graph COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/process_graph.py $<TARGET_FILE:biosphere>)
    add_test(NAME builder_drafts COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/builder.py $<TARGET_FILE:biosphere>)
    set_tests_properties(builder_drafts PROPERTIES TIMEOUT 90)
    add_test(NAME starter_gallery COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/gallery.py $<TARGET_FILE:biosphere>)
    set_tests_properties(starter_gallery PROPERTIES TIMEOUT 120)
    add_test(NAME interactive_cpu COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/interactive.py $<TARGET_FILE:biosphere>)
    set_tests_properties(interactive_cpu PROPERTIES TIMEOUT 120)
    add_test(NAME guided_tutorial COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/tutorial.py $<TARGET_FILE:biosphere>)
    set_tests_properties(guided_tutorial PROPERTIES TIMEOUT 90)
    add_test(NAME organism_editor COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/organism.py $<TARGET_FILE:biosphere>)
    set_tests_properties(organism_editor PROPERTIES TIMEOUT 90)
    add_test(NAME preview_receipt COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/preview_receipt.py)
    add_test(NAME spatial_inspector COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/spatial.py $<TARGET_FILE:biosphere>)
    add_test(NAME trace_inspector COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/relations.py $<TARGET_FILE:biosphere>)
    set_tests_properties(trace_inspector PROPERTIES TIMEOUT 90)
    add_test(NAME atlas_campaign COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/atlas.py $<TARGET_FILE:biosphere>)
    set_tests_properties(atlas_campaign PROPERTIES TIMEOUT 90)
    add_test(NAME museum_life COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/museum.py $<TARGET_FILE:biosphere>)
    set_tests_properties(museum_life PROPERTIES TIMEOUT 90)
    add_test(NAME visual_life COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/visual.py $<TARGET_FILE:biosphere>)
    set_tests_properties(visual_life PROPERTIES TIMEOUT 90)
    add_test(NAME research_notebook COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/notebook.py $<TARGET_FILE:biosphere>)
    add_test(NAME linked_analysis COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/analysis.py $<TARGET_FILE:biosphere>)
    set_tests_properties(linked_analysis PROPERTIES TIMEOUT 100)
    add_test(NAME queue_actions COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/queue_actions.py $<TARGET_FILE:biosphere>)
    set_tests_properties(queue_actions PROPERTIES TIMEOUT 100)
    if(UNIX)
      add_test(NAME neuro_five_site COMMAND ${Python3_EXECUTABLE} -I -B
               ${PROJECT_SOURCE_DIR}/tests/contract/neuro_five_site.py $<TARGET_FILE:biosphere>)
    endif()
    add_test(NAME learning_archive COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/learning_archive.py $<TARGET_FILE:biosphere>)
    add_test(NAME neuro_studio COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/neuro_studio.py $<TARGET_FILE:biosphere>)
    add_test(NAME studio_reconnect COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/studio.py $<TARGET_FILE:biosphere>)
    set_tests_properties(studio_reconnect PROPERTIES TIMEOUT 100)
    add_test(NAME project_lifecycle COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/lifecycle.py $<TARGET_FILE:biosphere>)
    add_test(NAME research_client COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/research_client.py $<TARGET_FILE:biosphere>)
    add_test(NAME python_client COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/python_client.py $<TARGET_FILE:biosphere>)
    set_tests_properties(python_client PROPERTIES TIMEOUT 90)
    add_test(NAME external_ports COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/external_ports.py $<TARGET_FILE:biosphere>)
    set_tests_properties(external_ports PROPERTIES TIMEOUT 120)
    add_test(NAME external_state COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/external_state.py $<TARGET_FILE:biosphere>)
    set_tests_properties(external_state PROPERTIES TIMEOUT 90)
    add_test(NAME external_progress COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/external_progress.py $<TARGET_FILE:biosphere>)
    set_tests_properties(external_progress PROPERTIES TIMEOUT 90)
    add_test(NAME consolidated_reporting COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/reporting.py $<TARGET_FILE:biosphere>)
    add_test(NAME project_runtime COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/project.py $<TARGET_FILE:biosphere>)
    set_tests_properties(project_runtime PROPERTIES TIMEOUT 180)
    if(BIOSPHERE_PROBE)
      add_test(NAME linked_analysis_${BIOSPHERE_PROBE} COMMAND ${Python3_EXECUTABLE} -I -B
               ${PROJECT_SOURCE_DIR}/tests/contract/analysis.py $<TARGET_FILE:biosphere> ${BIOSPHERE_PROBE})
      set_tests_properties(linked_analysis_${BIOSPHERE_PROBE} PROPERTIES TIMEOUT 180 LABELS hardware)
      add_test(NAME interactive_${BIOSPHERE_PROBE} COMMAND ${Python3_EXECUTABLE} -I -B
               ${PROJECT_SOURCE_DIR}/tests/contract/interactive.py $<TARGET_FILE:biosphere> ${BIOSPHERE_PROBE})
      set_tests_properties(interactive_${BIOSPHERE_PROBE} PROPERTIES TIMEOUT 180 LABELS hardware)
      add_test(NAME placement_${BIOSPHERE_PROBE} COMMAND ${Python3_EXECUTABLE}
               ${PROJECT_SOURCE_DIR}/tests/contract/placement.py $<TARGET_FILE:biosphere> ${BIOSPHERE_PROBE})
      set_tests_properties(placement_${BIOSPHERE_PROBE} PROPERTIES TIMEOUT 240 LABELS hardware)
      add_test(NAME project_${BIOSPHERE_PROBE} COMMAND ${Python3_EXECUTABLE}
               ${PROJECT_SOURCE_DIR}/tests/contract/project.py $<TARGET_FILE:biosphere> ${BIOSPHERE_PROBE})
      set_tests_properties(project_${BIOSPHERE_PROBE} PROPERTIES TIMEOUT 120 LABELS hardware)
    endif()
    add_test(NAME experimental_correctness COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/correctness.py $<TARGET_FILE:biosphere>)
    set_tests_properties(experimental_correctness PROPERTIES TIMEOUT 90)
    add_test(NAME life_restore COMMAND ${Python3_EXECUTABLE}
             ${PROJECT_SOURCE_DIR}/tests/contract/life.py $<TARGET_FILE:biosphere> $<TARGET_FILE:biosphere-life>)
    add_test(NAME threaded_rewrites COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/threaded_rewrites.py $<TARGET_FILE:biosphere>)
    set_tests_properties(threaded_rewrites PROPERTIES TIMEOUT 120)
    add_test(NAME threaded_grids COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/threaded_grids.py $<TARGET_FILE:biosphere>)
    set_tests_properties(threaded_grids PROPERTIES TIMEOUT 120)
    add_test(NAME device_placement COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/placement.py
             $<TARGET_FILE:biosphere>)
    add_test(NAME recipe_overrides COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/recipes.py
             $<TARGET_FILE:biosphere> $<TARGET_FILE:seed-square>)
    add_test(NAME contracts COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tests/contract/check.py
             $<TARGET_FILE:biosphere> $<TARGET_FILE:seed-square>)
    set_tests_properties(contracts PROPERTIES TIMEOUT 45)
  else()
    message(STATUS "Python 3.10+ absent: integration tests unavailable")
  endif()
endif()
if(BIOSPHERE_PROBE)
  include(cmake/Probe.cmake)
  if(BUILD_TESTING)
    add_executable(sparse-device tests/contract/sparse.cpp)
    configure_accelerator(sparse-device hypergraph)
    add_test(NAME sparse_${BIOSPHERE_PROBE} COMMAND sparse-device)
    set_tests_properties(sparse_${BIOSPHERE_PROBE} PROPERTIES LABELS hardware TIMEOUT 90)
  endif()
  if(BUILD_TESTING AND Python3_Interpreter_FOUND)
    resource_test(${BIOSPHERE_PROBE})
  endif()
endif()

if(BUILD_TESTING)
  find_package(SDL2 QUIET CONFIG)
  if(TARGET SDL2::SDL2)
    add_executable(biosphere-preview benchmarks/preview.cpp)
    target_link_libraries(biosphere-preview PRIVATE biosphere_core SDL2::SDL2 Threads::Threads)
    if(Python3_Interpreter_FOUND)
      add_test(NAME preview_telemetry COMMAND ${Python3_EXECUTABLE} -B
               ${PROJECT_SOURCE_DIR}/benchmarks/preview.py $<TARGET_FILE:biosphere-preview> --smoke)
    endif()
    if(APPLE)
      target_link_libraries(biosphere-preview PRIVATE objc)
    endif()
  endif()
  function(transport_benchmark target)
    add_executable(${target} benchmarks/transport.cpp)
    target_compile_options(${target} PRIVATE "$<$<COMPILE_LANGUAGE:CXX>:-Wall;-Wextra;-Wpedantic;-Werror>")
    if(TARGET SDL2::SDL2)
      target_compile_definitions(${target} PRIVATE BIOSPHERE_SDL)
      target_link_libraries(${target} PRIVATE SDL2::SDL2)
    endif()
  endfunction()
  add_executable(field-finite tests/contract/field_finite.cpp)
  target_link_libraries(field-finite PRIVATE biosphere_core)
  add_test(NAME field_finite COMMAND field-finite)
  foreach(engine life field)
    add_executable(minimal-${engine} benchmarks/minimal.cpp)
    target_link_libraries(minimal-${engine} PRIVATE biosphere_core)
    if(BIOSPHERE_PROBE)
      add_executable(minimal-${engine}-${BIOSPHERE_PROBE} benchmarks/minimal.cpp)
      configure_accelerator(minimal-${engine}-${BIOSPHERE_PROBE} ${engine})
    endif()
  endforeach()
  target_compile_definitions(minimal-life PRIVATE MINIMAL_LIFE)
  if(BIOSPHERE_PROBE)
    target_compile_definitions(minimal-life-${BIOSPHERE_PROBE} PRIVATE MINIMAL_LIFE)
  endif()
  if(Python3_Interpreter_FOUND)
    add_test(NAME campaign_overhead COMMAND ${Python3_EXECUTABLE} -I -B
             ${PROJECT_SOURCE_DIR}/tests/contract/overhead.py $<TARGET_FILE_DIR:biosphere>)
  endif()
  add_executable(transport-reference tests/contract/transport_reference.cpp)
  target_link_libraries(transport-reference PRIVATE biosphere_core)
  add_test(NAME transport_reference COMMAND transport-reference cpu)
  add_executable(coupled-transport-test tests/contract/coupled_transport.cpp)
  target_link_libraries(coupled-transport-test PRIVATE biosphere_core)
  add_test(NAME coupled_transport COMMAND coupled-transport-test)
  if(Python3_Interpreter_FOUND)
    add_test(NAME substrate_cli COMMAND ${Python3_EXECUTABLE} -B
             ${PROJECT_SOURCE_DIR}/tests/contract/substrate_cli.py $<TARGET_FILE:biosphere>)
    add_test(NAME uneven_benchmark COMMAND ${Python3_EXECUTABLE} -B
             ${PROJECT_SOURCE_DIR}/tests/contract/uneven_benchmark.py $<TARGET_FILE:biosphere-uneven>)
    add_test(NAME coupled_benchmark COMMAND ${Python3_EXECUTABLE} -B
             ${PROJECT_SOURCE_DIR}/tests/contract/coupled_benchmark.py
             $<TARGET_FILE:biosphere-transport> $<$<TARGET_EXISTS:SDL2::SDL2>:sdl>
             COMMAND_EXPAND_LISTS)
  endif()
  transport_benchmark(biosphere-transport)
  target_link_libraries(biosphere-transport PRIVATE biosphere_core)
  if(BIOSPHERE_PROBE)
    add_executable(transport-reference-${BIOSPHERE_PROBE} tests/contract/transport_reference.cpp)
    configure_accelerator(transport-reference-${BIOSPHERE_PROBE} field)
    add_test(NAME transport_reference_${BIOSPHERE_PROBE}
             COMMAND transport-reference-${BIOSPHERE_PROBE} ${BIOSPHERE_PROBE})
    set_tests_properties(transport_reference_${BIOSPHERE_PROBE} PROPERTIES LABELS hardware TIMEOUT 90)
    transport_benchmark(biosphere-transport-${BIOSPHERE_PROBE})
    configure_accelerator(biosphere-transport-${BIOSPHERE_PROBE} field)
  endif()
endif()

set(CPACK_GENERATOR TGZ)
set(CPACK_PACKAGE_VERSION "${PROJECT_VERSION}-dev")
set(CPACK_PACKAGE_FILE_NAME "Biosphere-${CPACK_PACKAGE_VERSION}-${CMAKE_SYSTEM_NAME}-${CMAKE_SYSTEM_PROCESSOR}")
if(BIOSPHERE_PROBE)
  string(APPEND CPACK_PACKAGE_FILE_NAME "-${BIOSPHERE_PROBE}")
else()
  string(APPEND CPACK_PACKAGE_FILE_NAME "-cpu")
endif()
include(CPack)
