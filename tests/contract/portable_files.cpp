#include "core/api.hpp"
#include <iostream>

int main(int argc, char **argv) {
    using namespace biosphere;
    if (argc != 2)
        return 2;
    const auto dir = fs::path(argv[1]) / u8"recording Δ";
    if (!fs::create_directories(dir))
        return 2;
    try {
        const auto file = dir / "sample.bin";
        const auto payload = std::string(131072, '\0') + "\r\n";
        publish(file, payload);
        if (read(file) != payload || file_digest(file) != digest(payload))
            throw std::runtime_error("binary publication mismatch");
        publish(file, "abc");
        if (read(file) != "abc" ||
            file_digest(file) != "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
            throw std::runtime_error("replacement mismatch");
        const auto blocked = dir / "existing";
        fs::create_directory(blocked);
        try {
            publish(blocked, "uncommitted");
            throw std::runtime_error("replaced directory");
        } catch (const std::system_error &) {
        }
        if (!fs::is_directory(blocked) ||
            std::distance(fs::directory_iterator(dir), fs::directory_iterator()) != 2)
            throw std::runtime_error("failed publication left files");
        fs::remove(file);
        fs::remove(blocked);
        fs::remove(dir);
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
