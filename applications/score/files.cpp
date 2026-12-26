#include "notation.h"
#include <cstdio>
#include <fstream>
#include <utility>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace piano {
using std::string;
using notation::check;
using notation::maxBytes;

namespace {
string extension(const std::filesystem::path& path) {
#ifdef _WIN32
    const auto& s = path.native();
    check(!s.starts_with(L"\\\\") && !s.starts_with(L"//") &&
              s.find(L':', path.root_name().native().size()) == s.npos && s.find(L'\0') == s.npos,
          "expected local file, no alternate streams");
#endif
    auto ext = path.extension().u8string();
    string result(ext.begin(), ext.end());
    for (auto& c : result)
        if (c >= 'A' && c <= 'Z')
            c = char(c - 'A' + 'a');
    return result;
}

void writeExclusive(const std::filesystem::path& path, const string& data) {
#ifdef _WIN32
    HANDLE h = CreateFileW(path.c_str(), GENERIC_WRITE | DELETE, 0, nullptr, CREATE_NEW,
                           FILE_ATTRIBUTE_NORMAL, nullptr);
    check(h != INVALID_HANDLE_VALUE, "cannot create output (existing or inaccessible file)");
    DWORD written = 0;
    bool ok = GetFileType(h) == FILE_TYPE_DISK &&
              WriteFile(h, data.data(), DWORD(data.size()), &written, nullptr) && written == data.size() &&
              FlushFileBuffers(h);
    if (!ok) {
        FILE_DISPOSITION_INFO drop{TRUE};
        SetFileInformationByHandle(h, FileDispositionInfo, &drop, sizeof(drop));
    }
    if (!CloseHandle(h))
        ok = false;
#else
    auto* f = std::fopen(path.c_str(), "wbx");
    check(f != nullptr, "cannot create output (existing or inaccessible file)");
    bool ok = std::fwrite(data.data(), 1, data.size(), f) == data.size();
    if (std::fclose(f))
        ok = false;
#endif
    check(ok, "failed to finish output (partial file possible)");
}
} // namespace

Score loadScore(const std::filesystem::path& path) {
    const auto ext = extension(path);
    check(ext == ".piano" || ext == ".mid" || ext == ".midi", "expected .piano/.mid/.midi");
    std::error_code ec;
    check(std::filesystem::is_regular_file(path, ec), "score must be a readable regular file");
    auto size = std::filesystem::file_size(path, ec);
    check(!ec && size > 0 && size <= maxBytes, "missing, empty or oversized score (8 MiB max)");
    std::ifstream file(path, std::ios::binary);
    string data(size_t(size), '\0');
    check(bool(file.read(data.data(), std::streamsize(size))) && file.peek() == EOF,
          "cannot read stable score");
    return notation::decode(std::move(data), ext == ".piano" ? notation::Format::Piano : notation::Format::Midi);
}

void savePiano(const Score& score, const std::filesystem::path& path) {
    notation::requireTextSource(score);
    check(extension(path) == ".piano", "expected .piano output");
    writeExclusive(path, notation::encodeText(score));
}

void saveMidi(const Score& score, const std::filesystem::path& path) {
    const auto ext = extension(path);
    check(ext == ".mid" || ext == ".midi", "expected .mid or .midi output");
    writeExclusive(path, notation::encodeMidi(score));
}
} // namespace piano
