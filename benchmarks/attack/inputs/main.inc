#include "channel.h"
#include <fstream>
#include <string_view>

namespace {
constexpr size_t count = 1000000;
constexpr Bits limit = std::bit_cast<Bits>(950.f);

void check(bool ok) {
    if (!ok)
        std::abort();
}
void checkControl() {
    check((_mm_getcsr() & ~63u) == normal);
}

template<class T>
std::vector<T> load(const char *name) {
    std::vector<T> values(count);
    std::ifstream file(name, std::ios::binary);
    check(bool(file.read(reinterpret_cast<char *>(values.data()), std::streamsize(sizeof(T) * count))));
    check(file.peek() == std::char_traits<char>::eof() && file.eof() && !file.bad());
    return values;
}

template<class T>
void write(const char *name, const std::vector<T> &values) {
    check(values.size() == count);
    std::ofstream file(name, std::ios::out | std::ios::binary);
    file.write(reinterpret_cast<const char *>(values.data()), std::streamsize(sizeof(T) * count));
    file.close();
    check(bool(file));
}

void examine(const Inputs &cases, const char *name) {
    std::vector<Trace> records;
    records.reserve(count);
    size_t mismatched = 0, changed = 0;
    for (const Contact &x : cases) {
        _mm_setcsr(normal);
        const Result a = base(x);
        checkControl();
        _mm_setcsr(normal);
        const Result b = first(x);
        checkControl();
        _mm_setcsr(normal);
        Trace record = observe(x);
        checkControl();
        check((a.force <= limit || a.force == 0x80000000u) && a.iterations >= 0 && a.iterations <= 7 &&
              a.stalls >= 0 && a.stalls <= 1);
        changed += record.result != a;
        mismatched += (a.force != a.plain || a != b);
        record.result = a;
        records.push_back(record);
    }
    write(name, records);
    std::printf("compared %zu observed %zu\n", mismatched, changed);
}

void intervene(const Inputs &cases, const std::vector<Trace> &trace, const char *name) {
    std::vector<Check> records;
    records.reserve(count);
    for (size_t i = 0; i < cases.size(); ++i) {
        _mm_setcsr(normal);
        Check result = inject(cases[i], trace[i]);
        checkControl();
        records.push_back(result);
    }
    write(name, records);
}
} // namespace

int main(int argc, char **argv) {
    const unsigned saved = _mm_getcsr();
    _mm_setcsr(normal);
    if (argc == 3 && std::string_view(argv[1]) == "generate")
        write(argv[2], original());
    else if (argc == 4 && std::string_view(argv[1]) == "solve")
        examine(load<Contact>(argv[2]), argv[3]);
    else if (argc == 5 && std::string_view(argv[1]) == "feed")
        intervene(load<Contact>(argv[2]), load<Trace>(argv[3]), argv[4]);
    else
        return 2;
    _mm_setcsr(saved);
}
