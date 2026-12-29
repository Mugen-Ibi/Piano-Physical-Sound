#define NOMINMAX
#include <windows.h>
#include <atelier/atelier.h>
#include <array>
#include <vector>
#include <stdexcept>
#include <cstdio>
#include <cmath>
#include <cstring>
#include <cstdlib>

static ULONG64 cycles() {
    ULONG64 count{};
    if (!QueryThreadCycleTime(GetCurrentThread(), &count))
        std::abort();
    return count;
}

static LONGLONG tick() {
    LARGE_INTEGER time;
    QueryPerformanceCounter(&time);
    return time.QuadPart;
}

struct Engine {
    HMODULE module;
    decltype(&atelier_create) create;
    decltype(&atelier_process) process;
    decltype(&atelier_reset) reset;
    decltype(&atelier_get_state) inspect;
    decltype(&atelier_destroy) destroy;
    explicit Engine(const char *path) {
        module = LoadLibraryA(path);
        if (!module) throw std::runtime_error(path);
        create = reinterpret_cast<decltype(create)>(GetProcAddress(module, "atelier_create"));
        process = reinterpret_cast<decltype(process)>(GetProcAddress(module, "atelier_process"));
        reset = reinterpret_cast<decltype(reset)>(GetProcAddress(module, "atelier_reset"));
        inspect = reinterpret_cast<decltype(inspect)>(GetProcAddress(module, "atelier_get_state"));
        destroy = reinterpret_cast<decltype(destroy)>(GetProcAddress(module, "atelier_destroy"));
        if (!create || !reset || !process || !inspect || !destroy)
            throw std::runtime_error("missing ABI");
    }
};

struct Result {
    std::array<float, 128> pcm{};
    atelier_state state{};
    ULONG64 cycles{};
    LONGLONG ticks{};
};

struct Case {
    unsigned rate, first, keys;
    int kind; // 0 held, 1 repeated, 2 alternating soft pedal with mixed velocities
};
constexpr Case cases[] = {
    {96000,21,88,1}, {48000,76,24,1}, {96000,21,88,0},
    {48000,60,1,1}, {48000,48,8,2}, {96000,21,88,2},
    {48000,21,88,1}, {96000,45,64,1}, {48000,48,8,1}, {48000,48,8,3}, {96000,21,88,4}
};

void trial(const Case &test, const Engine &api, atelier_engine *handle, std::vector<Result> &output) {
    if (api.reset(handle)) std::abort();
    Result discard;
    for (int i = -100; i < int(output.size()); ++i) {
        atelier_event events[89]{};
        unsigned count = 0;
        if (i == -100 || (test.kind && i % 32 == 0)) {
            const bool strike = i == -100 || i % 64 == 0;
            if (test.kind == 2 && strike)
                events[count++] = {0, ATELIER_CONTROL, 67, (i / 64) % 2 ? 127.f : 0.f};
            for (unsigned j = 0; j < test.keys; ++j) {
                float velocity = test.kind == 2 ? float(20 + (17*j + 43*((i+128)/64)) % 108) : 70.f;
                events[count++] = {test.kind == 4 ? 63u : 0u, unsigned(strike ? ATELIER_NOTE_ON : ATELIER_NOTE_OFF),
                                   test.first + j * (test.kind == 3 ? 3u : 1u), strike ? velocity : 0.f};
            }
        }
        auto &row = i < 0 ? discard : output[i];
        auto c = cycles();
        auto start = tick();
        auto status = api.process(handle, row.pcm.data(), 64, events, count);
        row.ticks = tick() - start;
        row.cycles = cycles() - c;
        row.state.size = sizeof(atelier_state);
        if (status || api.inspect(handle, &row.state)) std::abort();
    }
}

int main(int argc, char **argv) {
    if (argc != 7) return 2;
    Engine api[]{Engine(argv[1]), Engine(argv[2])};
    const int pairs = std::atoi(argv[3]), blocks = std::atoi(argv[4]), tests = std::atoi(argv[5]);
    unsigned backend = std::atoi(argv[6]);
    if (pairs < 1 || blocks < 64 || tests < 1 || tests > int(std::size(cases))) return 2;
    LARGE_INTEGER freq;
    QueryPerformanceFrequency(&freq);
    std::printf("rate,first,keys,kind,pair,first_api,i,cycles0,cycles1,ticks0,ticks1,hz\n");
    std::vector<Result> rows[2];
    for (auto &v : rows) v.resize(blocks);
    for (int j=0; j<tests; ++j) {
        const auto &test = cases[j];
        atelier_config config{sizeof(atelier_config), ATELIER_ABI_VERSION, test.rate, backend};
        atelier_engine *h[2]{};
        for (int id : {0, 1}) if (api[id].create(&config, h+id)) return 3;
        for (int pair=0; pair<pairs; ++pair) {
            const int first = (pair+j) % 2;
            for (int id : {first, 1-first}) trial(test, api[id], h[id], rows[id]);
            for (int i=0; i<blocks; ++i) {
                const auto &a = rows[0][i], &b = rows[1][i];
                if (std::memcmp(&a.state,&b.state,sizeof(a.state)) ||
                    std::memcmp(&a.pcm,&b.pcm,sizeof(a.pcm))) {
                    std::fprintf(stderr,"Mismatch case=%d pair=%d block=%d\n",j,pair,i);
                    return 4;
                }
                for (float x : a.pcm) if (!std::isfinite(x)) return 5;
                std::printf("%u,%u,%u,%d,%d,%d,%d,%llu,%llu,%lld,%lld,%lld\n",
                            test.rate,test.first,test.keys,test.kind,pair,first,i,
                            a.cycles,b.cycles,a.ticks,b.ticks,freq.QuadPart);
            }
        }
        for (int id : {0, 1}) api[id].destroy(h[id]);
    }
}
