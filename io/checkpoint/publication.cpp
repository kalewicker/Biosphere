#include "engines/hypergraph/hypergraph.hpp"
#include <cerrno>
#include <fcntl.h>
#include <system_error>
#include <unistd.h>

namespace biosphere::hypergraph {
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
             PublicationHook hook) {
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
        throw std::runtime_error("checkpoint already exists");
    if (hook)
        hook(batch, false);
    fs::rename(tmp, path);
    directory.flush();
    if (hook)
        hook(batch, true);
}

Json manifest(const Json &job, uint32_t batch, const std::string &bytes) {
    return {{"version", 1},
            {"schema", "BSHGRF01"},
            {"run_id", job.at("run_id")},
            {"attempt_id", job.at("attempt_id")},
            {"model_sha256", digest(job.at("model").dump())},
            {"batch", batch},
            {"bytes", bytes.size()},
            {"sha256", digest(bytes)}};
}
} // namespace

std::string commit_checkpoint(const fs::path &output, const Json &job, const State &s,
                              PublicationHook hook) {
    auto key = std::to_string(s.batch);
    auto bytes = snapshot(s);
    auto entry = manifest(job, s.batch, bytes);
    File directory(output, O_RDONLY | O_DIRECTORY);
    promote(output / (key + ".hg"), bytes, directory, s.batch, nullptr);
    promote(output / (key + ".manifest.json"), entry.dump() + "\n", directory, s.batch, hook);
    return entry.at("sha256").get<std::string>();
}

Json checkpoints(const fs::path &output, const Json &job) {
    Json entries = Json::array();
    uint32_t first = job.contains("restore") ? job.at("restore").at("tick").get<uint32_t>() : 0;
    const auto stop = job.at("stop").get<uint32_t>();
    // Only final names in the locked run's bounded batch range can commit a generation.
    for (uint32_t batch = first; batch <= stop; ++batch) {
        auto key = std::to_string(batch);
        auto path = output / (key + ".manifest.json");
        if (!fs::exists(path))
            continue;
        try {
            auto bytes = read(output / (key + ".hg"), 28 + 16 * 4096);
            auto entry = manifest(job, batch, bytes);
            auto raw = read(path, 4096);
            if (raw != entry.dump() + "\n")
                continue;
            decode(job.at("model"), batch, bytes);
            entry["manifest_sha256"] = digest(raw);
            entries.push_back(entry);
        } catch (const std::runtime_error &) {
            // An unreadable or invalid generation cannot supersede an older valid one.
        }
    }
    return entries;
}
} // namespace biosphere::hypergraph
