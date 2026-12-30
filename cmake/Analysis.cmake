# Build and install without a worker, Studio, project runtime or Python dependencies.
set(analysis_package share/biosphere/analysis/biosphere_analysis)
add_library(biosphere_analysis SHARED sdk/analysis/reader.cpp core/identity/files.cpp io/reports/table.cpp)
set_target_properties(biosphere_analysis PROPERTIES CXX_VISIBILITY_PRESET hidden VISIBILITY_INLINES_HIDDEN YES)
target_include_directories(biosphere_analysis PRIVATE ${PROJECT_SOURCE_DIR})
target_link_libraries(biosphere_analysis PRIVATE nlohmann_json::nlohmann_json OpenSSL::Crypto)
target_compile_options(biosphere_analysis PRIVATE -Wall -Wextra -Wpedantic -Werror)
install(TARGETS biosphere_analysis LIBRARY DESTINATION ${analysis_package} COMPONENT Analysis)
install(FILES sdk/include/biosphere_analysis.h DESTINATION include COMPONENT Analysis)
install(PROGRAMS sdk/analysis/biosphere-analyze DESTINATION bin COMPONENT Analysis)
install(FILES sdk/analysis/segments.py science/measurements/__init__.py
        science/measurements/__main__.py science/measurements/campaign.py
        science/measurements/histograms.py science/measurements/regimes.py
        science/measurements/recordings.py DESTINATION ${analysis_package} COMPONENT Analysis)
