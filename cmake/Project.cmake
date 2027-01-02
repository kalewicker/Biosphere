install(FILES scripts/first_use.py DESTINATION share/biosphere)
foreach(asset IN ITEMS examples/life.yaml examples/gray-scott.yaml examples/hypergraph.yaml)
  configure_file("${asset}" "project-runtime/${asset}" COPYONLY)
endforeach()
# Keep the same relative layout for Python modules and their frozen fixtures.
file(GLOB_RECURSE project_modules CONFIGURE_DEPENDS RELATIVE "${PROJECT_SOURCE_DIR}"
     biosphere/*.py runtime/*.py discovery/*.py distributed/*.py engines/assembler/*.py engines/chemistry/*.py engines/mesh/*.py engines/symbolic/*.py engines/coupled/*.py engines/neural/*.py
     science/measurements/*.py science/specimens/*.py)
foreach(asset IN LISTS project_modules)
  get_filename_component(folder "${asset}" DIRECTORY)
  configure_file("${asset}" "project-runtime/${asset}" COPYONLY)
  install(FILES "${asset}" DESTINATION "share/biosphere/project-runtime/${folder}")
endforeach()
foreach(asset IN ITEMS examples/neuro-clamp.json examples/volume.json examples/mesh-sheet.json examples/discovery-e07.json examples/coupled-e08.json
        examples/neural-e09.json examples/specimens-e10.json examples/distributed-e11.json
        protocols/discovery-e07.md protocols/study-v1.schema.json tests/fixtures/expected.json)
  get_filename_component(folder "${asset}" DIRECTORY)
  configure_file("${asset}" "project-runtime/${asset}" COPYONLY)
  install(FILES "${asset}" DESTINATION "share/biosphere/project-runtime/${folder}")
endforeach()
install(DIRECTORY examples/research DESTINATION share/biosphere/examples FILES_MATCHING PATTERN "*.json")
install(FILES examples/particles.json examples/particles-null.json examples/particles-invalid.json examples/volume.json examples/mesh.json examples/mesh-sheet.json examples/mesh-project.json examples/symbolic.json examples/symbolic-project.json examples/tokens.json examples/tokens-next.json
        examples/agents.json examples/agents-next.json examples/genomes.json examples/inheritance.json examples/selection.json examples/resource-panel.json examples/population.json examples/collective.json examples/ecology.json
        examples/research-grant.json examples/research-project.json
        examples/controller.json examples/controller-project.json examples/controller-life.yaml
        examples/search.json examples/regimes.json examples/innovation.json examples/alternating.json examples/design.json examples/chemistry.json examples/combination.json examples/autopsy.json examples/project.json examples/life-fork.json examples/histograms.json
        examples/growth.yaml DESTINATION share/biosphere/examples)
install(FILES examples/acceptance/E01/study.yaml DESTINATION share/biosphere/examples/acceptance/E01)

# Materialize self-contained, versioned lesson inputs in the build and installation.
set(gallery_root "${PROJECT_BINARY_DIR}/project-runtime/examples/gallery")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS examples/gallery/cards.json)
file(READ examples/gallery/cards.json cards)
string(JSON card_count LENGTH "${cards}")
math(EXPR last_card "${card_count}-1")
foreach(i RANGE ${last_card})
  string(JSON card GET "${cards}" ${i})
  string(JSON slug GET "${card}" slug)
  string(JSON source GET "${card}" source)
  set(folder "${gallery_root}/${slug}")
  configure_file("examples/${source}" "${folder}/study.yaml" COPYONLY)
  file(SHA256 "${folder}/study.yaml" checksum)
  string(JSON card SET "${card}" study_sha256 "\"${checksum}\"")
  string(JSON card SET "${card}" revision 1)
  string(JSON card SET "${card}" minimum_gate "\"M04\"")
  string(JSON card SET "${card}" data_rights "\"project_authored\"")
  file(CONFIGURE OUTPUT "${folder}/card.json" CONTENT "@card@\n" @ONLY)
  install(FILES "${folder}/study.yaml" "${folder}/card.json"
          DESTINATION "share/biosphere/project-runtime/examples/gallery/${slug}")
endforeach()
configure_file(tests/fixtures/field_bounds.json project-runtime/tests/fixtures/field_bounds.json COPYONLY)
install(FILES tests/fixtures/field_bounds.json DESTINATION share/biosphere/project-runtime/tests/fixtures)

set(family_root "${PROJECT_BINARY_DIR}/project-runtime/examples/families")
configure_file(examples/family-locks.json "${family_root}/locks.json" COPYONLY)
install(FILES "${family_root}/locks.json" DESTINATION share/biosphere/project-runtime/examples/families)
foreach(recipe IN ITEMS life.yaml gray-scott.yaml graph.json hypergraph.yaml particles.json agents.json
        tokens.json vm-copy.json vm-commit.json sparse-neural.json recursive.json mesh.json symbolic.json)
  configure_file("examples/${recipe}" "${family_root}/${recipe}" COPYONLY)
  install(FILES "examples/${recipe}" DESTINATION share/biosphere/project-runtime/examples/families)
endforeach()
