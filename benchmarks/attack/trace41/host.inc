// Host only. A donor file contains one key number and one mono force
// stream per width. The final tail is checked to have no active hammer.
namespace tracehost {
using Begin = unsigned (*)(unsigned, const float *, unsigned);
using Read = unsigned (*)(void *, unsigned, unsigned *);
static std::FILE *donor, *output;
static unsigned key, missed;
static float input[512];
static unsigned rows[512][88][14];
void init(bool replace) {
    if (replace) {
        donor = std::fopen("donor.bin", "rb");
        require(donor, "donor open");
    } else {
        output = std::fopen("observed.bin", "wbx");
        require(output, "trace open");
    }
}
void before(Begin begin, unsigned phase, unsigned n) {
    require(n <= 512, "capacity");
    key = phase < 132 ? key : 0;
    if (donor && phase < 132) {
        if (!phase) {
            require(std::fread(&key, sizeof(key), 1, donor) == 1 && key >= 21 && key <= 108, "key");
            missed = 0;
        }
        require(std::fread(input, sizeof(float), n, donor) == n, "donor read");
    }
    require(!begin(key, input, n), "begin");
}
void after(Read read, unsigned phase, unsigned n) {
    unsigned skips{};
    require(!read(phase < 132 ? rows : nullptr, n, &skips), "trace read");
    if (output && phase < 132)
        require(std::fwrite(rows, sizeof(rows[0]), n, output) == n, "trace write");
    missed += skips;
    if (donor && phase == 131)
        std::fprintf(stderr, "%u %u\n", key, missed);
}
void finish() {
    if (donor)
        require(std::fgetc(donor) == EOF && !std::ferror(donor) && !std::fclose(donor), "donor EOF");
    if (output)
        require(!std::fclose(output), "trace close");
}
}
