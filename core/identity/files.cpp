#include "core/evidence.hpp"
#include "core/api.hpp"
#include <algorithm>
#include <array>
#include <cerrno>
#include <cstdlib>
#ifdef _WIN32
#include <windows.h>
#include <bcrypt.h>
#include <atomic>
#else
#include <unistd.h>
#include <openssl/evp.h>
#endif
#include <fstream>
#include <memory>
#include <set>
#include <sstream>

namespace biosphere {
std::string read(const fs::path &path, size_t limit) {
    const auto length =
        fs::is_regular_file(fs::symlink_status(path)) ? fs::file_size(path) : limit + 1;
    if (length > limit)
        throw std::runtime_error("missing, non-regular or oversized file: " + path.string());
    std::ifstream f(path, std::ios::binary);
    std::string data(length, '\0');
    if (!f.read(data.data(), data.size()))
        throw std::runtime_error("read failed: " + path.string());
    return data;
}
void publish(const fs::path &path, const std::string &data) {
    fs::create_directories(path.parent_path());
#ifdef _WIN32
    static std::atomic<unsigned long long> serial{0};
    auto tmp = path;
    tmp += L".tmp." + std::to_wstring(GetCurrentProcessId()) + L"." + std::to_wstring(++serial);
    auto file = CreateFileW(tmp.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW,
                            FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE)
        throw std::system_error(GetLastError(), std::system_category(), "create temporary file");
    DWORD error = ERROR_SUCCESS;
    for (size_t offset = 0; offset < data.size();) {
        DWORD written = 0;
        auto chunk = static_cast<DWORD>(std::min<size_t>(data.size() - offset, 1048576));
        if (!WriteFile(file, data.data() + offset, chunk, &written, nullptr)) {
            error = GetLastError();
            break;
        }
        if (!written) {
            error = ERROR_WRITE_FAULT;
            break;
        }
        offset += written;
    }
    if (!CloseHandle(file) && !error)
        error = GetLastError();
    if (!error && !MoveFileExW(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING))
        error = GetLastError();
    if (error) {
        DeleteFileW(tmp.c_str());
        throw std::system_error(error, std::system_category(), "publish file");
    }
#else
    auto tmp = path.string() + ".tmp.XXXXXX";
    auto fail = [&](int error) {
        throw std::system_error(error, std::generic_category(), "cannot publish " + path.string());
    };
    int fd = mkstemp(tmp.data());
    if (fd < 0)
        fail(errno);
    size_t offset = 0;
    int error = 0;
    while (offset < data.size()) {
        auto n = ::write(fd, data.data() + offset, data.size() - offset);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0) {
            error = n < 0 ? errno : EIO;
            break;
        }
        offset += static_cast<size_t>(n);
    }
    if (::close(fd) && !error)
        error = errno;
    if (!error && ::rename(tmp.c_str(), path.c_str()))
        error = errno;
    if (error) {
        ::unlink(tmp.c_str());
        fail(error);
    }
#endif
}
static std::string hash_stream(std::istream &stream) {
    unsigned char bytes[32];
#ifdef _WIN32
    BCRYPT_HASH_HANDLE handle = nullptr;
    if (!BCRYPT_SUCCESS(BCryptCreateHash(BCRYPT_SHA256_ALG_HANDLE, &handle, nullptr, 0, nullptr, 0, 0)))
        throw std::runtime_error("SHA-256 initialization failed");
    std::unique_ptr<void, decltype(&BCryptDestroyHash)> ctx(handle, BCryptDestroyHash);
    std::array<unsigned char, 65536> buf;
    while (stream) {
        stream.read(reinterpret_cast<char *>(buf.data()), buf.size());
        if (!BCRYPT_SUCCESS(BCryptHashData(ctx.get(), buf.data(), static_cast<ULONG>(stream.gcount()), 0)))
            throw std::runtime_error("SHA-256 update failed");
    }
    if (!stream.eof() || stream.bad() || !BCRYPT_SUCCESS(BCryptFinishHash(ctx.get(), bytes, sizeof(bytes), 0)))
#else
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    if (!ctx || EVP_DigestInit_ex(ctx.get(), EVP_sha256(), nullptr) != 1)
        throw std::runtime_error("SHA-256 initialization failed");
    std::array<char, 65536> buf;
    while (stream) {
        stream.read(buf.data(), buf.size());
        if (EVP_DigestUpdate(ctx.get(), buf.data(), stream.gcount()) != 1)
            throw std::runtime_error("SHA-256 update failed");
    }
    if (!stream.eof() || stream.bad() || EVP_DigestFinal_ex(ctx.get(), bytes, nullptr) != 1)
#endif
        throw std::runtime_error("SHA-256 read or finalization failed");
    std::string hex;
    for (auto b : bytes) {
        constexpr auto digits = "0123456789abcdef";
        hex += digits[b >> 4];
        hex += digits[b & 15];
    }
    return hex;
}
std::string digest(const std::string &bytes) {
    std::istringstream in(bytes);
    return hash_stream(in);
}
std::string file_digest(const fs::path &path) {
    std::ifstream in(path, std::ios::binary);
    return hash_stream(in);
}
Json parse_json(const std::string &data) {
    std::vector<std::set<std::string>> keys;
    return Json::parse(data, [&](int depth, Json::parse_event_t event, Json &value) {
        using E = Json::parse_event_t;
        if (depth > 48)
            throw std::runtime_error("JSON nesting limit exceeded");
        if (event == E::object_start)
            keys.emplace_back();
        if (event == E::key && !keys.back().insert(value.get<std::string>()).second)
            throw std::runtime_error("duplicate JSON key");
        if (event == E::object_end)
            keys.pop_back();
        return true;
    });
}
Json evidence(const fs::path &dir, const Json &outcome) {
    auto raw = read(dir / "output/evidence.json", evidence_limit(true));
    if (digest(raw) != outcome.at("evidence_sha256").get<std::string>())
        throw std::runtime_error("attempt evidence digest mismatch");
    auto trace = parse_json(raw);
    if (raw.size() > evidence_limit(false) &&
        trace.value("operation", "") != "field.gray_scott.step.v1")
        throw std::runtime_error("oversized non-field evidence");
    return trace;
}
} // namespace biosphere
