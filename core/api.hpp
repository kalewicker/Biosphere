#pragma once
#include <filesystem>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <string>

namespace biosphere {
namespace fs = std::filesystem;
using Json = nlohmann::json;
struct PublicationError : std::runtime_error {
    using std::runtime_error::runtime_error;
};
std::string read(const fs::path &path, size_t limit = 1024 * 1024);
void publish(const fs::path &path, const std::string &data);
std::string digest(const std::string &bytes);
std::string file_digest(const fs::path &path);
const Json &operation_catalog();
Json parse_json(const std::string &data);
Json evidence(const fs::path &dir, const Json &outcome);
enum class RecipeUse { study, fork, historical };
Json draft_source(const std::string &recipe);
Json compile(const std::string &recipe, RecipeUse use = RecipeUse::study,
             const Json &overrides = Json::object());
struct PreparedWorker;
Json launch(const fs::path &binary, const fs::path &dir, int seconds, bool field = false,
            const Json *live = nullptr, PreparedWorker *prepared = nullptr);
Json observations(const fs::path &root, bool replay = false);
Json journal(const fs::path &root, bool logical);
Json progress(const fs::path &root, bool samples = false);
Json pause_external(const fs::path &root);
Json inspect_external(const fs::path &root, int tick);
bool restore_external(const fs::path &parent, int tick, const fs::path &root,
                      const fs::path &binary, const Json &patch);
bool run(const fs::path &recipe, const fs::path &root, const fs::path &binary,
         const Json &overrides = Json::object());
void verify_placement(const Json &lock);
fs::path select_worker(Json &lock, const fs::path &directory, PreparedWorker *prepared = nullptr);
bool run_native(const fs::path &recipe, const fs::path &root, const fs::path &worker,
                const fs::path &parent = {}, int tick = 0, int edge_cap = 0,
                const Json &overrides = Json::object(), const Json &placement = nullptr);
bool fork_life(const fs::path &parent, const fs::path &plan_file, const fs::path &root,
               const fs::path &worker);
bool replay_fork(const fs::path &parent, const fs::path &root, const fs::path &worker);
bool resume_native(const fs::path &root, const fs::path &directory);
bool resume(const fs::path &root, const fs::path &binary);
bool report(const fs::path &root);
Json query(const fs::path &root, int first, int last, const std::string &run,
           const std::string &series, bool selected);
} // namespace biosphere
