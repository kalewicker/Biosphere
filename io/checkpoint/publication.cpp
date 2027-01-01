#include "io/checkpoint/publication.hpp"
#include "engines/field/field.hpp"
#include "engines/hypergraph/hypergraph.hpp"
#include "engines/lattice/life.hpp"
#include "io/storage/writer.hpp"
#include <algorithm>
#include <bitset>
#include <cerrno>
#include <charconv>
#include <cmath>
#include <fcntl.h>
#include <system_error>
#ifdef _WIN32
#include <windows.h>
#else
#include <unistd.h>
#endif

namespace biosphere::checkpoint {
namespace {
#ifdef _WIN32
struct File {
    HANDLE handle;
    explicit File(const fs::path &path)
        : handle(CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW,
                             FILE_ATTRIBUTE_NORMAL, nullptr)) {
        if (handle == INVALID_HANDLE_VALUE)
            throw std::system_error(GetLastError(), std::system_category(), "open checkpoint");
    }
    File(const File &) = delete;
    ~File() {
        if (handle != INVALID_HANDLE_VALUE)
            CloseHandle(handle);
    }
    size_t append(const char *data, size_t size) {
        DWORD written = 0;
        auto chunk = static_cast<DWORD>(std::min<size_t>(size, 1048576));
        if (!WriteFile(handle, data, chunk, &written, nullptr))
            throw std::system_error(GetLastError(), std::system_category(), "write checkpoint");
        if (!written)
            throw std::runtime_error("empty checkpoint write");
        return written;
    }
    void flush() {
        if (!FlushFileBuffers(handle) || !CloseHandle(handle))
            throw std::system_error(GetLastError(), std::system_category(), "flush checkpoint");
        handle = INVALID_HANDLE_VALUE;
    }
};

struct Directory {
    explicit Directory(const fs::path &path) {
        if (!fs::is_directory(path))
            throw std::runtime_error("missing checkpoint directory");
    }
    void promote(const fs::path &tmp, const fs::path &path) {
        if (!MoveFileExW(tmp.c_str(), path.c_str(), MOVEFILE_WRITE_THROUGH))
            throw std::system_error(GetLastError(), std::system_category(), "commit checkpoint");
    }
    // Windows uses write-through moves above. Directory fsync is unavailable.
    void flush() {}
};
#else
struct File {
    int fd;
    explicit File(const fs::path &path, int flags = O_CREAT | O_EXCL | O_WRONLY) : fd(open(path.c_str(), flags, 0600)) {
        if (fd < 0)
            throw std::system_error(errno, std::generic_category(), path.string());
    }
    File(const File &) = delete;
    ~File() {
        if (fd >= 0)
            close(fd);
    }
    size_t append(const char *data, size_t size) {
        ssize_t n;
        do {
            n = write(fd, data, size);
        } while (n < 0 && errno == EINTR);
        if (n <= 0)
            throw std::system_error(n < 0 ? errno : EIO, std::generic_category(),
                                    "checkpoint write");
        return static_cast<size_t>(n);
    }
    void flush() {
        if (fsync(fd) < 0)
            throw std::system_error(errno, std::generic_category(), "checkpoint fsync");
    }
};

struct Directory : File {
    explicit Directory(const fs::path &path) : File(path, O_RDONLY | O_DIRECTORY) {}
    void promote(const fs::path &tmp, const fs::path &path) { fs::rename(tmp, path); }
};
#endif

void promote(const fs::path &path, const std::string &bytes, Directory &directory, uint32_t batch,
             Hook hook, bool marker) {
    auto tmp = path;
    tmp += ".tmp";
    File file(tmp);
    if (hook)
        hook(batch, marker ? Phase::manifest_open : Phase::data_open);
    size_t offset = 0;
    while (offset < bytes.size()) {
        auto length = hook && !offset && bytes.size() > 1 ? bytes.size() / 2 : bytes.size() - offset;
        offset += file.append(bytes.data() + offset, length);
        if (hook && offset < bytes.size())
            hook(batch, marker ? Phase::manifest_partial : Phase::data_partial);
    }
    if (hook)
        hook(batch, marker ? Phase::manifest_written : Phase::data_written);
    file.flush();
    if (read(tmp, bytes.size()) != bytes)
        throw std::runtime_error("checkpoint readback mismatch");
    if (fs::exists(path))
        throw std::runtime_error("cannot publish existing checkpoint " + path.string());
    if (hook)
        hook(batch, marker ? Phase::manifest_staged : Phase::data_staged);
    directory.promote(tmp, path);
    if (hook)
        hook(batch, marker ? Phase::manifest_renamed : Phase::data_renamed);
    directory.flush();
    if (hook)
        hook(batch, marker ? Phase::committed : Phase::data_published);
}

const char *suffix(Format format) {
    return format == Format::life ? ".life" : format == Format::field ? ".field" : ".hg";
}

// Sample boundary verification decodes the full snapshot. H2 manifests
// also decode the frontier. Only legacy generations need another decode.
void validate_legacy(Format format, const Json &job, uint32_t step, const std::string &bytes) {
    if (job.contains("sample_protocol") || (format == Format::graph && job.contains("birth_protocol")))
        return;
    const auto &model = job.at("model");
    if (format == Format::life)
        life::decode(life::grid_of(model), step, bytes);
    else if (format == Format::field)
        field::decode(field::grid_of(model), step, bytes);
    else
        hypergraph::decode(model, step, bytes);
}

// The bounded native profiles measure once per committed logical step. Keep the
// entire local prefix so rolling retention never strands a measurement segment.
void attach_samples(Json &entry, const Json &job, Format format, uint32_t step,
                    const Json &samples, const std::string &bytes) {
    if (!job.contains("sample_protocol"))
        return;
    uint32_t start = job.contains("restore") ? job.at("restore").at("tick").get<uint32_t>() : 0;
    if (job.at("sample_protocol") != 1 || start > step || !samples.is_array() ||
        samples.size() != step - start + 1)
        throw std::runtime_error("invalid sample coverage");
    for (const auto &value : samples) {
        if (format == Format::field) {
            if (!value.is_array() || value.size() != 2 || !value[0].is_number() ||
                !value[1].is_number() || !std::isfinite(value[0].get<float>()) ||
                !std::isfinite(value[1].get<float>()))
                throw std::runtime_error("invalid field sample");
        } else if (!value.is_number_unsigned() || value > 16 * 1024 * 1024)
            throw std::runtime_error("invalid population sample");
    }
    const auto &model = job.at("model");
    Json boundary;
    if (format == Format::field) {
        auto grid = field::grid_of(model);
        auto cells = field::decode(grid, step, bytes);
        auto center = cells[(grid.height / 2) * grid.width + grid.width / 2];
        boundary = {center.u, center.v};
    } else if (format == Format::life) {
        auto cells = life::decode(life::grid_of(model), step, bytes);
        boundary = std::count(cells.begin(), cells.end(), uint8_t{1});
    } else
        boundary = hypergraph::decode(model, step, bytes).edges.size();
    if (samples.back() != boundary)
        throw std::runtime_error("sample disagrees with checkpoint");
    entry["samples"] = samples;
    entry["sample_sha256"] = digest(samples.dump());
}

Json manifest(const Json &job, Format format, uint32_t step, const std::string &bytes) {
    Json entry = {{"version", 1},
                  {"schema", bytes.substr(0, 8)},
                  {"run_id", job.at("run_id")},
                  {"attempt_id", job.at("attempt_id")},
                  {"model_sha256", digest(job.at("model").dump())},
                  {"bytes", bytes.size()},
                  {"sha256", digest(bytes)}};
    if (format == Format::graph && job.contains("birth_protocol")) {
        if (job.at("birth_protocol") != 2 ||
            job.at("model").at("parameters").at("rule") != "double_live")
            throw std::runtime_error("invalid birth protocol");
        entry["version"] = 2;
        entry["lineage"] = job.value("lineage_truncated", false) ? "truncated" : "complete";
        entry["birth_ids"] = hypergraph::decode(job.at("model"), step, bytes).births;
        entry["birth_sha256"] = digest(entry.at("birth_ids").dump());
    }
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
                   const std::string &bytes, const Json &samples, Hook hook, bool protective,
                   const std::vector<std::string> *births) {
    fs::create_directories(output);
    auto key = std::to_string(step);
    for (auto ext : {suffix(format), ".manifest.json"}) {
        auto path = output / (key + ext);
        if (fs::exists(fs::symlink_status(path)))
            throw std::runtime_error("cannot publish existing checkpoint " + path.string());
    }
    validate_legacy(format, job, step, bytes);
    auto entry = manifest(job, format, step, bytes);
    attach_samples(entry, job, format, step, samples, bytes);
    if (births && entry.at("birth_ids") != *births)
        throw std::runtime_error("H2 lineage does not match checkpoint");
    if (protective)
        entry["protective"] = true;
    Directory directory(output);
    promote(output / (key + suffix(format)), bytes, directory, step, hook, false);
    promote(output / (key + ".manifest.json"), entry.dump() + "\n", directory, step, hook, true);
    return entry.at("sha256").get<std::string>();
}

void retire(const fs::path &output, uint32_t tick, bool keep_frame) {
    Directory directory(output);
    auto key = std::to_string(tick);
    fs::remove(output / (key + ".manifest.json"));
    directory.flush();
    if (!keep_frame) {
        fs::remove(output / (key + ".life"));
        directory.flush();
    }
}

Generation load(const fs::path &output, const Json &job, Format format, uint32_t step) {
    const auto first = job.contains("restore") ? job.at("restore").at("tick").get<uint32_t>() : 0;
    const auto stop = job.at("stop").get<uint32_t>();
    const auto period = job.at("record").at("checkpoint_every").get<uint32_t>();
    if (!period || step < first || step > stop || stop > max_step(format))
        throw std::runtime_error("invalid checkpoint generation");
    auto key = std::to_string(step);
    auto path = output / (key + ".manifest.json");
    if (!fs::is_regular_file(fs::symlink_status(path)))
        throw std::runtime_error("missing checkpoint manifest");
    uint64_t limit = 4096;
    if (format == Format::field)
        limit = storage::field_manifest_bytes(step);
    else if (format == Format::life)
        limit = storage::life_manifest_bytes(stop);
    else if (job.contains("birth_protocol"))
        limit += 35 * 4096;
    auto raw = read(path, limit);
    auto bytes = read(output / (key + suffix(format)),
                      format == Format::graph ? 28 + 16 * 4096 : 16 * 1024 * 1024 + 28);
    auto entry = manifest(job, format, step, bytes);
    if (job.contains("sample_protocol")) {
        auto document = parse_json(raw);
        if (!document.contains("samples"))
            throw std::runtime_error("missing checkpoint samples");
        attach_samples(entry, job, format, step, document.at("samples"), bytes);
    }
    if (format != Format::graph && step != first && step != stop && step % period)
        entry["protective"] = true;
    if (raw != entry.dump() + "\n")
        throw std::runtime_error("checkpoint manifest mismatch");
    validate_legacy(format, job, step, bytes);
    entry["manifest_sha256"] = digest(raw);
    return {std::move(entry), std::move(bytes)};
}

Json verified(const fs::path &output, const Json &job, Format format) {
    Json entries = Json::array();
    uint32_t first = job.contains("restore") ? job.at("restore").at("tick").get<uint32_t>() : 0;
    const auto stop = job.at("stop").get<uint32_t>();
    const auto period = job.at("record").at("checkpoint_every").get<uint32_t>();
    if (!period || first > stop || stop > max_step(format))
        throw std::runtime_error("invalid checkpoint range");
    // Include off-cadence protective and terminal checkpoints. Enumerate sparse
    // output once, then validate canonical names in ascending generation order.
    std::bitset<max_grid_steps + 1> candidates;
    if (!fs::is_directory(output))
        return entries;
    size_t scanned = 0;
    for (const auto &file : fs::directory_iterator(output)) {
        // A cluttered directory must not make discovery unbounded. Fall back
        // to testing each possible generation directly.
        if (++scanned > 2 * (stop - first + 1) + 16) {
            candidates.set();
            break;
        }
        auto name = file.path().filename().string();
        constexpr std::string_view suffix = ".manifest.json";
        if (!name.ends_with(suffix))
            continue;
        uint32_t step;
        auto end = name.data() + name.size() - suffix.size();
        auto parsed = std::from_chars(name.data(), end, step);
        if (parsed.ec == std::errc{} && parsed.ptr == end && step >= first && step <= stop)
            candidates.set(step);
    }
    for (uint32_t step = first; step <= stop; ++step) {
        if (!candidates.test(step))
            continue;
        try {
            auto entry = load(output, job, format, step).entry;
            entry.erase("samples");
            entry.erase("birth_ids"); // Keep only the commitment in the catalog.
            entries.push_back(entry);
        } catch (const Json::exception &) {
            // A torn generation may be syntactically invalid.
        } catch (const std::runtime_error &) {
            // Invalid generations cannot supersede earlier commits.
        }
    }
    return entries;
}

void catalog(const fs::path &root, Json &summary, Format format) {
    auto &entries = summary["checkpoints"] = Json::array();
    size_t selected = 0;
    for (const auto &attempt : summary.at("attempts")) {
        auto dir = root / attempt.at("path").get<std::string>();
        auto job = parse_json(read(dir / "input.json", 8 * 1024 * 1024));
        auto valid = verified(dir / "output", job, format);
        Json steps = Json::array();
        for (const auto &entry : valid) {
            entries.push_back(entry);
            steps.push_back(entry.at("step"));
        }
        if (attempt.at("selected") == true) {
            // Grid summarization already authenticated each trace in attempt order.
            const auto &trace = summary.at(format == Format::field ? "field" : "life").at(selected++);
            if (trace.at("run_id") != attempt.at("run_id") || steps != trace.at("checkpoints"))
                throw std::runtime_error("invalid checkpoint manifest");
        }
    }
}
} // namespace biosphere::checkpoint
