// Hold the first write in flight. The third enqueue must block until it completes.
#include "io/storage/writer.hpp"
#include <future>
#include <iostream>
#include <unistd.h>

using namespace biosphere;
namespace {
std::promise<void> entered, release_write;
void slow(const fs::path &path, const std::string &bytes) {
    if (bytes == "one") {
        entered.set_value();
        release_write.get_future().wait();
    }
    publish(path, bytes);
}
void broken(const fs::path &, const std::string &) {
    throw std::system_error(ENOSPC, std::generic_category());
}
} // namespace

int main(int argc, char **argv) {
    using namespace std::chrono_literals;
    if (argc != 2)
        return 2;
    auto root = fs::path(argv[1]) / ("writer-test-" + std::to_string(getpid()));
    if (!fs::create_directory(root))
        return 2;
    {
        Meter meter;
        storage::Writer w(root, 3, Json::object(), slow);
        w.enqueue(root / "item", "one");
        entered.get_future().wait();
        w.enqueue(root / "item", "two");
        auto blocked = std::async(std::launch::async, [&] { w.enqueue(root / "item", "end"); });
        auto state = blocked.wait_for(100ms);
        release_write.set_value();
        blocked.get();
        w.finish(false, &meter);
        auto metrics = parse_json(read(root / "writer.json"));
        if (state != std::future_status::timeout || read(root / "item") != "end" ||
            metrics.at("meter").at("writer_wait_ns") == 0 ||
            metrics.at("backpressure_waits") != 1 || metrics.at("peak_pending_bytes") != 6 ||
            metrics.at("pending_bytes") != 0 || metrics.at("payload_bytes") != 9)
            return 1;
    }
    {
        storage::Writer w(root, 3, Json::object(), broken);
        try {
            w.enqueue(root / "unused", "no");
            w.drain();
            return 1;
        } catch (const std::system_error &error) {
            if (error.code().value() != ENOSPC)
                return 1;
        }
    }
    fs::remove_all(root);
}
