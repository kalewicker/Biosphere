include(FetchContent)
option(BIOSPHERE_SYSTEM_DEPS "Use installed JSON and YAML packages without downloading" OFF)
if(BIOSPHERE_SYSTEM_DEPS)
  find_package(nlohmann_json 3.11 REQUIRED)
  find_package(yaml-cpp 0.8 REQUIRED)
else()
  set(JSON_BuildTests OFF CACHE BOOL "" FORCE)
  set(YAML_CPP_BUILD_TESTS OFF CACHE BOOL "" FORCE)
  set(YAML_CPP_BUILD_TOOLS OFF CACHE BOOL "" FORCE)
  set(YAML_CPP_BUILD_CONTRIB OFF CACHE BOOL "" FORCE)
  FetchContent_Declare(json
    URL https://codeload.github.com/nlohmann/json/tar.gz/refs/tags/v3.12.0
    URL_HASH SHA256=4b92eb0c06d10683f7447ce9406cb97cd4b453be18d7279320f7b2f025c10187)
  FetchContent_Declare(yaml-cpp
    URL https://codeload.github.com/jbeder/yaml-cpp/tar.gz/refs/tags/0.8.0
    URL_HASH SHA256=fbe74bbdcee21d656715688706da3c8becfd946d92cd44705cc6098bb23b3a16)
  # yaml-cpp 0.8 still declares compatibility with pre-3.5 CMake.
  set(CMAKE_POLICY_VERSION_MINIMUM 3.5)
  FetchContent_MakeAvailable(json yaml-cpp)
endif()
find_package(SQLite3 3.38 REQUIRED)
find_package(OpenSSL REQUIRED COMPONENTS Crypto)
if(NOT TARGET SQLite3::SQLite3)
  add_library(SQLite3::SQLite3 ALIAS SQLite::SQLite3)
endif()
