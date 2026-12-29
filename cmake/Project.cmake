foreach(asset IN ITEMS examples/life.yaml examples/gray-scott.yaml examples/hypergraph.yaml)
  configure_file("${asset}" "project-runtime/${asset}" COPYONLY)
endforeach()
# Keep the same relative layout for Python modules and their frozen fixtures.
file(GLOB_RECURSE project_modules CONFIGURE_DEPENDS RELATIVE "${PROJECT_SOURCE_DIR}"
     biosphere/*.py runtime/*.py discovery/*.py distributed/*.py engines/assembler/*.py engines/chemistry/*.py engines/coupled/*.py engines/neural/*.py
     science/measurements/*.py science/specimens/*.py)
foreach(asset IN LISTS project_modules)
  get_filename_component(folder "${asset}" DIRECTORY)
  configure_file("${asset}" "project-runtime/${asset}" COPYONLY)
  install(FILES "${asset}" DESTINATION "share/biosphere/project-runtime/${folder}")
endforeach()
foreach(asset IN ITEMS examples/discovery-e07.json examples/coupled-e08.json
        examples/neural-e09.json examples/specimens-e10.json examples/distributed-e11.json
        protocols/discovery-e07.md tests/fixtures/expected.json)
  get_filename_component(folder "${asset}" DIRECTORY)
  configure_file("${asset}" "project-runtime/${asset}" COPYONLY)
  install(FILES "${asset}" DESTINATION "share/biosphere/project-runtime/${folder}")
endforeach()
install(FILES examples/design.json examples/chemistry.json examples/combination.json examples/autopsy.json examples/project.json examples/life-fork.json examples/histograms.json
        examples/growth.yaml DESTINATION share/biosphere/examples)
install(FILES examples/acceptance/E01/study.yaml DESTINATION share/biosphere/examples/acceptance/E01)
