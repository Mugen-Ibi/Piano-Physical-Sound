#include <atelier/atelier.h>
#include <math.h>
#include <stdio.h>
int main(void) {
    const atelier_config config = {sizeof(atelier_config), ATELIER_ABI_VERSION, 48000, ATELIER_AUTO};
    const atelier_event events[] = {{0, ATELIER_CONTROL, 64, 127}, {13, ATELIER_NOTE_ON, 69, 91},
                                    {420, ATELIER_NOTE_OFF, 69, 0}};
    atelier_engine *instrument = NULL;
    if (atelier_abi_version() != ATELIER_ABI_VERSION || atelier_create(&config, &instrument))
        return 1;
    float out[1024];
    int ok = atelier_process(instrument, out, 512, events, 3) == ATELIER_OK;
    atelier_destroy(instrument);
    if (!ok)
        return 2;
    double energy = 0;
    for (unsigned i = 0; i < 1024; ++i)
        energy += out[i] * out[i];
    printf("Atelier %s, ABI %u, energy %.8f\n", atelier_version(), (unsigned)atelier_abi_version(), energy);
    return !(energy > 1e-8 && isfinite(energy));
}
