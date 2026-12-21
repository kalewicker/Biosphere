#include "io/checkpoint/publication.hpp"
#include "engines/field/field.hpp"
#include "engines/hypergraph/hypergraph.hpp"
#include "engines/lattice/life.hpp"
#include <cerrno>
#include <fcntl.h>
#include <system_error>
#include <unistd.h>

namespace biosphere::checkpoint {
namespace {
struct File {
    int fd;
    File(const fs::path &path, int flags) : fd(open(path.c_str(), flags, 0600)) {
        if (fd < 0)
            throw std::system_error(errno, std::generic_category(), path.string());
    }
    File(const File &) = delete;
    ~File() {
        if (fd >= 0)
            close(fd);
    }
    void flush() {
        if (fsync(fd) < 0)
            throw std::system_error(errno, std::generic_category(), "checkpoint fsync");
    }
};

void promote(const fs::path &path, const std::string &bytes, File &directory, uint32_t batch,
             Hook hook, bool marker) {
    auto tmp = fs::path(path.string() + ".tmp");
    File file(tmp, O_CREAT | O_EXCL | O_WRONLY);
    size_t offset = 0;
    while (offset < bytes.size()) {
        auto n = write(file.fd, bytes.data() + offset, bytes.size() - offset);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            throw std::system_error(n < 0 ? errno : EIO, std::generic_category(),
                                    "checkpoint write");
        offset += n;
    }
    file.flush();
    if (read(tmp, bytes.size()) != bytes)
        throw std::runtime_error("checkpoint readback mismatch");
    if (fs::exists(path))
        throw std::runtime_error("cannot publish existing checkpoint " + path.string());
    if (hook)
        hook(batch, marker ? Phase::manifest_staged : Phase::data_staged);
    fs::rename(tmp, path);
    directory.flush();
    if (hook)
        hook(batch, marker ? Phase::committed : Phase::data_published);
}

const char *suffix(Format format) {
    return format == Format::life ? ".life" : format == Format::field ? ".field" : ".hg";
}

void validate(Format format, const Json &model, uint32_t step, const std::string &bytes) {
    if (format == Format::life)
        life::decode(life::grid_of(model), step, bytes);
    else if (format == Format::field)
        field::decode(field::grid_of(model), step, bytes);
    else
        hypergraph::decode(model, step, bytes);
}

Json manifest(const Json &job, Format format, uint32_t step, const std::string &bytes) {
    Json entry = {{"version", 1},
                  {"schema", bytes.substr(0, 8)},
                  {"run_id", job.at("run_id")},
                  {"attempt_id", job.at("attempt_id")},
                  {"model_sha256", digest(job.at("model").dump())},
                  {"bytes", bytes.size()},
                  {"sha256", digest(bytes)}};
    // Preserve the original E03 hypergraph wire format.
    if (format == Format::graph)
        entry["batch"] = step;
    else {
        entry["step"] = step;
        entry["job_sha256"] = digest(job.dump());
    }
    return entry;
}
} // namespace

std::string commit(const fs::path &output, const Json &job, Format format, uint32_t step,
                   const std::string &bytes, Hook hook, bool protective) {
    fs::create_directories(output);
    auto key = std::to_string(step);
    for (auto ext : {suffix(format), ".manifest.json"}) {
        auto path = output / (key + ext);
        if (fs::exists(fs::symlink_status(path)))
            throw std::runtime_error("cannot publish existing checkpoint " + path.string());
    }
    validate(format, job.at("model"), step, bytes);
    auto entry = manifest(job, format, step, bytes);
    if (protective)
        entry["protective"] = true;
    File directory(output, O_RDONLY | O_DIRECTORY);
    promote(output / (key + suffix(format)), bytes, directory, step, hook, false);
    promote(output / (key + ".manifest.json"), entry.dump() + "\n", directory, step, hook, true);
    return entry.at("sha256").get<std::string>();
}

void retire(const fs::path &output, uint32_t tick, bool keep_frame) {
    File directory(output, O_RDONLY | O_DIRECTORY);
    auto key = std::to_string(tick);
    fs::remove(output / (key + ".manifest.json"));
    directory.flush();
    if (!keep_frame) {
        fs::remove(output / (key + ".life"));
        directory.flush();
    }
}

Json verified(const fs::path &output, const Json &job, Format format) {
    Json entries = Json::array();
    uint32_t first = job.contains("restore") ? job.at("restore").at("tick").get<uint32_t>() : 0;
    const auto stop = job.at("stop").get<uint32_t>();
    const auto period = job.at("record").at("checkpoint_every").get<uint32_t>();
    if (!period || stop > 256)
        throw std::runtime_error("invalid checkpoint range");
    // Graph termination can produce an off-cadence final checkpoint.
    for (uint32_t step = first; step <= stop; ++step) {
        auto key = std::to_string(step);
        auto path = output / (key + ".manifest.json");
        try {
            if (!fs::is_regular_file(fs::symlink_status(path)))
                continue;
            auto raw = read(path, 4096);
            auto bytes = read(output / (key + suffix(format)),
                              format == Format::graph ? 28 + 16 * 4096 : 16 * 1024 * 1024 + 28);
            auto entry = manifest(job, format, step, bytes);
            if (format != Format::graph && step != first && step != stop && step % period)
                entry["protective"] = true;
            if (raw != entry.dump() + "\n")
                continue;
            validate(format, job.at("model"), step, bytes);
            entry["manifest_sha256"] = digest(raw);
            entries.push_back(entry);
        } catch (const std::runtime_error &) {
            // Invalid generations cannot supersede earlier commits.
        }
    }
    return entries;
}

void catalog(const fs::path &root, Json &summary, Format format) {
    auto &entries = summary["checkpoints"] = Json::array();
    for (const auto &attempt : summary.at("attempts")) {
        auto dir = root / attempt.at("path").get<std::string>();
        auto job = parse_json(read(dir / "input.json", 8 * 1024 * 1024));
        auto valid = verified(dir / "output", job, format);
        Json steps = Json::array();
        for (const auto &entry : valid) {
            entries.push_back(entry);
            steps.push_back(entry.at("step"));
        }
        if (attempt.at("selected") == true && steps != evidence(dir, attempt).at("checkpoints"))
            throw std::runtime_error("invalid checkpoint manifest");
    }
}
} // namespace biosphere::checkpoint
