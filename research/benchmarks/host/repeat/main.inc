// Appended to the private copy of the R41d host's ABI declarations and
// Instance. This offline runner accepts counted, immediate events on stdin.
U readU() {
    U x;
    require(std::fread(&x, sizeof x, 1, stdin) == 1, "input ended");
    return x;
}

void sequence(const Library &api, U id) {
    const U width = readU(), rate = readU(), calls = readU();
    require((width == 1 || width == 2) && rate == 48000 && calls > 0 && calls < 2000, "case header");
    Instance piano(api, id, width, rate);
    for (U j = 0; j < calls; ++j) {
        const U frames = readU(), items = readU();
        require(frames && frames <= 1024 && items <= 128, "block header");
        for (U k = 0; k < items; ++k) {
            const U kind = readU(), number = readU(), value = readU();
            require(value <= 127, "invalid event");
            if (kind == ATELIER_NOTE_ON) piano.on(number, value);
            else if (kind == ATELIER_NOTE_OFF && value == 0) piano.off(number);
            else if (kind == ATELIER_CONTROL) piano.cc(number, value);
            else require(false, "event type");
        }
        piano.render(frames, nearest);
    }
}
} // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t **argv) {
    require(_setmode(_fileno(stdin), _O_BINARY) != -1, "binary input");
    require(_setmode(_fileno(stdout), _O_BINARY) != -1, "binary output");
#else
int main(int argc, char **argv) {
#endif
    require(argc == 2, "library required");
    const U saved = _mm_getcsr();
    Library api(argv[1]);
    require(api.abi_version() == ATELIER_ABI_VERSION, "wrong ABI version");
    const U n = readU();
    require(n > 0 && n <= 8192, "history count");
    for (U id = 0; id < n; ++id)
        sequence(api, id);
    require(std::fgetc(stdin) == EOF && std::feof(stdin), "trailing data");
    _mm_setcsr(saved);
    require(std::fflush(stdout) == 0, "flush");
}
