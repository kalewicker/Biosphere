#include "core/api.hpp"
#include "engines/hypergraph/hypergraph.hpp"
#include "io/storage/writer.hpp"
#ifndef BIOSPHERE_CAMPAIGN_CLI
#include "engines/recursive/arena.hpp"
#include "sdk/host/cli.hpp"
#include "substrate.hpp"
#endif
#include <cstdlib>
#include <iostream>
#include <string_view>
#ifdef _WIN32
#include <windows.h>
#else
#include <unistd.h>
#endif
#include <vector>

#include <charconv>
#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif
static biosphere::fs::path worker_dir() {
    namespace fs = std::filesystem;
#ifdef _WIN32
    std::wstring path(32768, L'\0');
    auto length = GetModuleFileNameW(nullptr, path.data(), static_cast<DWORD>(path.size()));
    if (!length || length >= path.size())
        throw std::runtime_error("cannot locate worker");
    path.resize(length);
    return fs::canonical(path).parent_path();
#elif defined(__APPLE__)
    uint32_t size = 0;
    _NSGetExecutablePath(nullptr, &size);
    std::string path(size, '\0');
    if (_NSGetExecutablePath(path.data(), &size))
        throw std::runtime_error("cannot locate worker");
    return fs::canonical(path.c_str()).parent_path();
#else
    return fs::canonical("/proc/self/exe").parent_path();
#endif
}
struct RecipeOptions {
    biosphere::Json overrides = biosphere::Json::object();
    biosphere::fs::path engine;
    biosphere::Json placement;
    RecipeOptions(int argc, char **argv, int first, std::string_view command) {
        bool dry = false;
        for (int i = first; i < argc; ++i) {
            std::string_view option(argv[i]);
            if (option == "--dry-run" && command == "plan" && !dry) {
                dry = true;
            } else if (option == "--placement-lock" && (command == "run" || command == "plan") &&
                       engine.empty() &&
                       placement.is_null() && i + 1 < argc) {
                placement = biosphere::parse_json(argv[++i]);
                if (!placement.is_object())
                    throw std::runtime_error("invalid placement lock");
            } else if (option == "--engine" && command == "run" && engine.empty() &&
                       placement.is_null() && i + 1 < argc) {
                engine = argv[++i];
                if (engine.empty())
                    throw std::runtime_error("empty engine path");
            } else if (option == "--set" && i + 1 < argc) {
                std::string spec(argv[++i]);
                auto eq = spec.find('=');
                if (eq == std::string::npos)
                    throw std::runtime_error("expected --set /pointer=JSON");
                auto key = spec.substr(0, eq);
                if (overrides.contains(key))
                    throw std::runtime_error("conflicting overrides: " + key);
                overrides[key] = biosphere::parse_json(spec.substr(eq + 1));
            } else {
                throw std::runtime_error("invalid or incomplete recipe option: " + std::string(option));
            }
        }
    }
};

int main(int argc, char **argv) {
    using namespace biosphere;
    const std::string_view command = argc > 1 ? argv[1] : "";
    try {
        if (command == "draft-source" && argc == 3) {
            std::cout << draft_source(read(argv[2])).dump() << '\n';
            return 0;
        }
#ifndef BIOSPHERE_CAMPAIGN_CLI
        if (((command == "substrate" && (argc == 5 || argc == 6)) ||
             (command == "recursive" && (argc == 6 || argc == 7))) &&
            std::string_view(argv[argc - 2]) == "--backend") {
            std::string backend = argv[argc - 1];
            if (backend != "metal" && backend != "cuda" && backend != "rocm")
                throw std::invalid_argument("expected metal, cuda or rocm");
            auto kind = command == "recursive" ? "recursive" : parse_json(read(argv[2], 32 * 1024 * 1024)).at("kind").get<std::string>();
            if (kind == "vm-batch")
                kind = "vm";
            const bool point = kind == "neuro.circuit.v1";
            if (point)
                kind = "point";
            if (command == "substrate" && !point && kind != "neural" && kind != "vm" && kind != "particle" && !(kind == "graph" && argc == 5))
                throw std::invalid_argument("expected a graph, VM, neural or particle request");
            auto worker = worker_dir() / ("biosphere-" + kind + "-" + backend);
            argv[argc - 2] = nullptr;
            argv[1] = const_cast<char *>(worker.c_str());
            execv(worker.c_str(), argv + 1);
            throw std::runtime_error("unavailable " + kind + " backend: " + backend + (point ? " for request" : ""));
        }
        if (command == "substrate" && (argc == 3 || argc == 4)) {
            auto request = parse_json(read(argv[2], 32 * 1024 * 1024));
            Json previous;
            if (argc == 4) {
                previous = parse_json(read(argv[3], 64 * 1024 * 1024));
                if (!previous.is_object())
                    throw std::invalid_argument("expected a substrate result");
            }
            std::cout << substrate::run(request, previous).dump() << '\n';
            return 0;
        }
        if (command == "recursive-plan" && argc == 3) {
            std::cout << recursive::run(parse_json(read(argv[2])), {}, {}).dump() << '\n';
            return 0;
        }
        if (command == "recursive" && (argc == 4 || argc == 5) && *argv[3] &&
            (argc == 4 || *argv[4])) {
            auto result = recursive::run(parse_json(read(argv[2])), argv[3], argc == 5 ? argv[4] : "");
            std::cout << result.dump() << '\n';
            return result.at("stop_reason") == "horizon" ? 0 : 1;
        }
        if (command == "project" || command == "studio" || command == "gallery") {
            auto bin = worker_dir();
            auto entry = bin / "project-runtime/runtime/entry.py";
            if (!fs::is_regular_file(entry))
                entry = bin.parent_path() / "share/biosphere/project-runtime/runtime/entry.py";
            if (!fs::is_regular_file(entry))
                throw std::runtime_error("project runtime missing from installation");
            std::vector<std::string> args{"python3",      "-I",    "-B",
                                          entry.string(), "--bin", bin.string()};
            if (command != "project")
                args.emplace_back(command);
            args.insert(args.end(), argv + 2, argv + argc);
            std::vector<char *> cmd;
            for (auto &arg : args)
                cmd.push_back(arg.data());
            cmd.push_back(nullptr);
            execvp(cmd[0], cmd.data());
            throw std::runtime_error("project requires python3 on PATH");
        }
        if (command == "sdk")
            return sdk::command(argc, argv, worker_dir());
#endif
        if (command == "version" && argc == 2)
            std::cout << "Biosphere " << BIOSPHERE_VERSION << '\n';
        else if (command == "operations" && argc == 2)
            std::cout << operation_catalog().dump(2) << '\n';
        else if (command == "validate" && argc >= 3) {
            RecipeOptions options(argc, argv, 3, command);
            auto lock = compile(read(argv[2]), RecipeUse::study, options.overrides);
            std::cout << "valid: " << lock.at("jobs").size() << " jobs\n";
        } else if (command == "plan" && argc >= 3) {
            RecipeOptions options(argc, argv, 3, command);
            auto plan = compile(read(argv[2]), RecipeUse::study, options.overrides);
            if (plan.at("profile") != "external") {
                if (!options.placement.is_null())
                    plan["placement"] = options.placement;
                select_worker(plan, worker_dir());
                plan["storage"] = storage::project(plan);
                const auto &stop = plan.at("recipe").at("execution").at("stop");
                if (plan.at("profile") == "hypergraph") {
                    for (const auto &[key, model] : plan.at("models").items())
                        if (model.at("parameters").at("rule") == "double_live")
                            plan["growth_forecast"][key] =
                                hypergraph::growth_forecast(model, stop.at("at"));
                }
                plan["clock"] = {{"unit", stop.at("clock")},
                                 {"origin", 0},
                                 {"order", Json::array({"logical_time"})},
                                 {"stop_boundary", "committed_" + stop.at("clock").get<std::string>()}};
            }
            std::cout << plan.dump() << '\n';
        } else if (command == "run" && argc >= 4) {
            RecipeOptions options(argc, argv, 4, command);
            if (!options.engine.empty())
                return run(argv[2], argv[3], options.engine, options.overrides) ? 0 : 1;
            return run_native(argv[2], argv[3], worker_dir(), {}, 0, 0, options.overrides,
                              options.placement) ? 0 : 1;
        } else if (command == "fork" && argc == 5) {
            return fork_life(argv[2], argv[3], argv[4], worker_dir()) ? 0 : 1;
        } else if (command == "replay" && argc == 4) {
            return replay_fork(argv[2], argv[3], worker_dir()) ? 0 : 1;
        } else if (command == "pause" && argc == 3) {
            std::cout << pause_external(argv[2]).dump() << '\n';
        } else if ((command == "inspect" && argc == 4) ||
                   (command == "restore" &&
                    (argc == 5 || (argc == 7 && std::string_view(argv[5]) == "--edge-cap") ||
                     ((argc == 7 || (argc == 9 && std::string_view(argv[7]) == "--patch")) &&
                      std::string_view(argv[5]) == "--engine")))) {
            int tick = 0;
            std::string_view arg = argv[3];
            auto [end, error] = std::from_chars(arg.data(), arg.data() + arg.size(), tick);
            if (arg == "latest")
                tick = -1;
            else if (error != std::errc{} || end != arg.data() + arg.size() || tick < 0)
                throw std::runtime_error("invalid restore tick");
            if (command == "inspect") {
                std::cout << inspect_external(argv[2], tick).dump() << '\n';
                return 0;
            }
            if (argc >= 7 && std::string_view(argv[5]) == "--engine") {
                Json patch;
                if (argc == 9) {
                    patch = parse_json(argv[8]);
                    if (!patch.is_object())
                        throw std::runtime_error("expected external patch object");
                }
                return restore_external(argv[2], tick, argv[4], argv[6], patch) ? 0 : 1;
            }
            int cap = 0;
            if (argc == 7) {
                std::string_view value = argv[6];
                auto [last, err] = std::from_chars(value.data(), value.data() + value.size(), cap);
                if (err != std::errc{} || last != value.data() + value.size() || cap <= 0)
                    throw std::runtime_error("invalid edge cap");
            }
            return run_native(fs::path(argv[2]) / "study.yaml", argv[4], worker_dir(), argv[2],
                              tick, cap)
                       ? 0
                       : 1;
        } else if (command == "resume" && argc == 3) {
            return resume_native(argv[2], worker_dir()) ? 0 : 1;
        } else if (command == "resume" && argc == 5 && std::string_view(argv[3]) == "--engine") {
            return resume(argv[2], argv[4]) ? 0 : 1;
        } else if (command == "journal" &&
                   (argc == 3 || (argc == 4 && std::string_view(argv[3]) == "--logical"))) {
            std::cout << journal(argv[2], argc == 4).dump() << '\n';
        } else if (command == "observe" &&
                   (argc == 3 || (argc == 4 && std::string_view(argv[3]) == "--replay"))) {
            std::cout << observations(argv[2], argc == 4).dump() << '\n';
        } else if (command == "progress" &&
                   (argc == 3 || (argc == 4 && std::string_view(argv[3]) == "--samples"))) {
            std::cout << progress(argv[2], argc == 4).dump() << '\n';
        } else if (command == "query" && argc >= 5) {
            auto time = [](std::string_view arg) {
                int value = 0;
                auto [end, error] = std::from_chars(arg.data(), arg.data() + arg.size(), value);
                if (error != std::errc{} || end != arg.data() + arg.size() || value < 0)
                    throw std::runtime_error("invalid query time");
                return value;
            };
            std::string run_id, series;
            bool selected = false;
            for (int i = 5; i < argc; ++i) {
                std::string_view key(argv[i]);
                if (key == "--selected" && !selected)
                    selected = true;
                else if (key == "--run" && run_id.empty() && i + 1 < argc && *argv[i + 1])
                    run_id = argv[++i];
                else if (key == "--series" && series.empty() && i + 1 < argc && *argv[i + 1])
                    series = argv[++i];
                else
                    throw std::runtime_error("invalid query option");
            }
            std::cout << query(argv[2], time(argv[3]), time(argv[4]), run_id, series, selected).dump()
                      << '\n';
        } else if ((command == "report" || command == "reindex") && argc == 3) {
            return report(argv[2]) ? 0 : 1;
        } else {
            std::cerr << "Usage: biosphere version | operations | validate RECIPE | plan RECIPE [--dry-run]\n"
                      << "       validate, plan and run accept repeated --set /pointer=JSON\n"
#ifndef BIOSPHERE_CAMPAIGN_CLI
                      << "       biosphere sdk new|check|bench|run|rule|compile|execute|migrate|inspect ...\n"
#endif
                      << "       biosphere run RECIPE NEW_CAMPAIGN [--engine EXECUTABLE]\n"
                      << "       biosphere fork LIFE_CAMPAIGN PLAN.json NEW_CAMPAIGN\n"
                      << "       biosphere replay FORK_CAMPAIGN NEW_CAMPAIGN\n"
                      << "       biosphere restore NATIVE_CAMPAIGN STEP|latest NEW_CAMPAIGN "
                         "[--edge-cap N]\n"
#ifndef BIOSPHERE_CAMPAIGN_CLI
                      << "       biosphere substrate REQUEST.json [PREVIOUS.json]\n"
                      << "       biosphere substrate REQUEST.json [PREVIOUS.json] --backend metal|cuda|rocm\n"
                      << "       biosphere recursive-plan PLAN.json\n"
                      << "       biosphere recursive PLAN.json NEW_DIRECTORY [PARENT] [--backend metal|cuda|rocm]\n"
                      << "       biosphere gallery list|create SLUG PROJECT|verify PROJECT\n"
                      << "       biosphere studio [PROJECT]\n"
                      << "       biosphere project --help\n"
#endif
                      << "       biosphere resume CAMPAIGN [--engine EXECUTABLE]\n"
                      << "       biosphere pause CAMPAIGN | inspect CAMPAIGN TICK|latest\n"
                      << "       biosphere restore CAMPAIGN TICK|latest CHILD --engine PATH "
                         "[--patch JSON]\n"
                      << "       biosphere journal CAMPAIGN [--logical]\n"
                      << "       biosphere observe CAMPAIGN [--replay]\n"
                      << "       biosphere progress CAMPAIGN [--samples]\n"
                      << "       biosphere query CAMPAIGN FIRST LAST [--run ID] [--series NAME] "
                         "[--selected]\n"
                      << "       biosphere report CAMPAIGN | reindex CAMPAIGN\n";
            return command == "--help" ? 0 : 2;
        }
        return 0;
    } catch (const PublicationError &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        // Only project adapters distinguish publication from execution failure.
        return std::getenv("BIOSPHERE_PROJECT_ADAPTER") ? 76 : 2;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
