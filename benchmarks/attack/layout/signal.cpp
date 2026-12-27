#include "atelier/piano.h"
#include <cstdio>
#include <fcntl.h>
#include <io.h>
int main() {
    _setmode(_fileno(stdout), _O_BINARY);
    for (auto mode : {piano::Backend::SSE2, piano::Backend::AVX2}) {
        piano::Piano model(96000, mode);
        if (model.diagnostics().backend != mode) return 1;
        float frames[128];
        for (int i = 0; i < 1000; ++i) {
            if (i == 0) model.control(64, 127);
            if (i == 500) model.control(64, 65);
            if (i == 800) model.control(64, 0);
            for (int k = 0; k < 88; ++k) {
                int key = 21 + 37*k%88;
                if (i == 2 || i == 601) model.noteOn(key, 82);
                if (i == 400 || i == 750) model.noteOff(key);
            }
            model.render(frames, 64);
            if (std::fwrite(frames, sizeof(float), 128, stdout) != 128) return 2;
        }
    }
}
