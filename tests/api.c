/* C11-only ABI, error, lifetime, ordering and timing checks. */
#include <atelier/atelier.h>
#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

#define CHECK(p) do { if (!(p)) { fprintf(stderr, "%s:%d %s\n", __FILE__, __LINE__, #p); return 1; } } while (0)
#define OK(call) CHECK((call) == ATELIER_OK)

static int run(uint32_t backend) {
    atelier_engine *e = NULL;
    atelier_config config = {sizeof(atelier_config), ATELIER_ABI_VERSION, 48000, backend};
    atelier_state state = {0};
    float value = 0;
    if (!atelier_backend_available(backend)) {
        CHECK(atelier_create(&config, &e) == ATELIER_UNSUPPORTED_BACKEND && e == NULL);
        return 0;
    }
    OK(atelier_create(&config, &e));
    CHECK(e != NULL);
    CHECK(atelier_get_state(e, &state) == ATELIER_ABI_MISMATCH);
    state.size = sizeof(state);
    OK(atelier_get_state(e, &state));
    CHECK(state.size == 56 && state.sample_rate == 48000 && state.events == 0 && state.frames == 0);
    CHECK(state.backend == (backend ? backend : atelier_backend_available(ATELIER_AVX2) ? ATELIER_AVX2 : ATELIER_SSE2));
    for (unsigned id = 1; id <= 6; ++id) {
        atelier_parameter_info info = {0};
        CHECK(atelier_describe_parameter(id, &info) == ATELIER_ABI_MISMATCH);
        info.size = sizeof(info);
        OK(atelier_describe_parameter(id, &info));
        CHECK(info.minimum < info.maximum && info.initial == 1.f);
        OK(atelier_get_parameter(e, id, &value));
        CHECK(value == info.initial);
        OK(atelier_set_parameter(e, id, info.minimum));
        OK(atelier_get_parameter(e, id, &value));
        CHECK(value == info.minimum);
        OK(atelier_set_parameter(e, id, info.maximum));
        CHECK(atelier_set_parameter(e, id, info.minimum - 1) == ATELIER_INVALID_PARAMETER);
        CHECK(atelier_set_parameter(e, id, info.maximum + 1) == ATELIER_INVALID_PARAMETER);
        CHECK(atelier_set_parameter(e, id, NAN) == ATELIER_INVALID_PARAMETER);
        OK(atelier_get_parameter(e, id, &value));
        CHECK(value == info.maximum);
        OK(atelier_set_parameter(e, id, info.initial));
    }
    CHECK(atelier_set_parameter(e, 0, 1) == ATELIER_INVALID_PARAMETER);
    CHECK(atelier_get_parameter(e, UINT32_MAX, &value) == ATELIER_INVALID_PARAMETER);
    CHECK(atelier_note_on(e, 20, 127) == ATELIER_INVALID_EVENT);
    CHECK(atelier_note_on(e, 108, 128) == ATELIER_INVALID_EVENT);
    CHECK(atelier_note_off(e, 109) == ATELIER_INVALID_EVENT);
    CHECK(atelier_control(e, 66, UINT32_MAX) == ATELIER_INVALID_EVENT);
    CHECK(atelier_control(e, 65, 127) == ATELIER_INVALID_EVENT);
    OK(atelier_reset(e));
    float a[2048], b[2048];
    for (unsigned i = 0; i < 2048; ++i)
        a[i] = b[i] = -10.f;
    const atelier_event phrase[] = {
        {0, ATELIER_PARAMETER, ATELIER_DYNAMICS, 1.3f},
        {1, ATELIER_NOTE_ON, 60, 110}, {1, ATELIER_CONTROL, 66, 127},
        {1, ATELIER_NOTE_ON, 61, 72}, {68, ATELIER_NOTE_OFF, 60, 0},
        {200, ATELIER_CONTROL, 64, 64}, {201, ATELIER_CONTROL, 67, 50},
        {1023, ATELIER_NOTE_ON, 61, 0}
    };
    OK(atelier_process(e, NULL, 0, NULL, 0));
    CHECK(atelier_process(e, NULL, 1, NULL, 0) == ATELIER_INVALID_ARGUMENT);
    CHECK(atelier_process(e, a, 1, NULL, 1) == ATELIER_INVALID_ARGUMENT);
    CHECK(atelier_process(e, a, ATELIER_MAX_FRAMES + 1, NULL, 0) == ATELIER_LIMIT_EXCEEDED);
    CHECK(atelier_process(e, a, 1024, phrase, ATELIER_MAX_EVENTS + 1) == ATELIER_LIMIT_EXCEEDED);
    CHECK(atelier_process(e, a, 0, phrase, 1) == ATELIER_INVALID_EVENT);
    CHECK(atelier_process(e, a, 1023, phrase, 8) == ATELIER_INVALID_EVENT);
    const atelier_event invalid[] = {
        {0, ATELIER_NOTE_ON, 60, 1}, {5, ATELIER_PARAMETER, 0, 1}, {7, ATELIER_NOTE_OFF, 60, 50},
        {9, ATELIER_NOTE_ON, 60, 1.1f}, {11, ATELIER_CONTROL, 64, INFINITY},
        {12, ATELIER_NOTE_ON, 21, NAN}, {14, 57, 34, 1}, {15, ATELIER_PARAMETER, 1, NAN}
    };
    for (unsigned i = 0; i < sizeof(invalid)/sizeof(invalid[0]); ++i) {
        const atelier_event events[] = {phrase[1], invalid[i]};
        CHECK(atelier_process(e, a, 1024, events, 2) != ATELIER_OK);
    }
    CHECK(memcmp(a, b, sizeof(a)) == 0);
    OK(atelier_get_state(e, &state));
    CHECK(state.events == 0 && state.frames == 0 && state.held_keys == 0);
    OK(atelier_get_parameter(e, ATELIER_DYNAMICS, &value));
    CHECK(value == 1);
    OK(atelier_process(e, a, 1024, phrase, 8));
    OK(atelier_get_state(e, &state));
    CHECK(state.events == 8 && state.frames == 1024 && state.held_keys == 0 && state.latched_keys == 1);
    CHECK(state.sostenuto == 1 && state.soft == 50/127.f && state.sustain == 64/127.f && state.rail > 0);
    CHECK(a[0] == 0 && a[1] == 0);
    float energy = 0;
    for (unsigned i = 0; i < 2048; ++i)
        energy += a[i]*a[i];
    CHECK(energy > .000001f && isfinite(energy));
    CHECK(atelier_set_sample_rate(e, 96001) == ATELIER_UNSUPPORTED_RATE);
    OK(atelier_get_state(e, &state));
    CHECK(state.frames == 1024 && state.latched_keys == 1 && state.sample_rate == 48000);
    OK(atelier_reset(e));
    OK(atelier_get_parameter(e, ATELIER_DYNAMICS, &value));
    CHECK(value == 1.3f);
    OK(atelier_process(e, b, 1, NULL, 0));
    OK(atelier_note_on(e, 60, 110));
    OK(atelier_control(e, 66, 127));
    OK(atelier_note_on(e, 61, 72));
    OK(atelier_process(e, b + 2, 67, NULL, 0));
    OK(atelier_note_off(e, 60));
    OK(atelier_process(e, b + 136, 132, NULL, 0));
    OK(atelier_control(e, 64, 64));
    OK(atelier_process(e, b + 400, 1, NULL, 0));
    OK(atelier_control(e, 67, 50));
    OK(atelier_process(e, b + 402, 822, NULL, 0));
    OK(atelier_note_on(e, 61, 0));
    OK(atelier_process(e, b + 2046, 1, NULL, 0));
    CHECK(memcmp(a, b, sizeof(a)) == 0);
    OK(atelier_set_sample_rate(e, 96000));
    OK(atelier_get_state(e, &state));
    CHECK(state.frames == 0 && state.events == 0 && state.sample_rate == 96000);
    CHECK(state.rail == 0 && state.latched_keys == 0);
    OK(atelier_get_parameter(e, ATELIER_DYNAMICS, &value));
    CHECK(value == 1.3f);
    OK(atelier_note_on(e, 108, 127));
    OK(atelier_control(e, 123, 0));
    OK(atelier_control(e, 121, 0));
    OK(atelier_control(e, 120, 0));
    OK(atelier_process(e, a, 1024, NULL, 0));
    OK(atelier_get_state(e, &state));
    CHECK(state.events == 4 && state.frames == 1024);
    for (unsigned i = 0; i < 2048; ++i)
        CHECK(a[i] == 0);
    atelier_destroy(e);
    return 0;
}

int main(void) {
    atelier_config config = {0};
    atelier_engine *p = NULL;
    CHECK(sizeof(atelier_event) == 16 && sizeof(atelier_config) == 16 && sizeof(atelier_state) == 56);
    CHECK(offsetof(atelier_state, frames) == 40);
    CHECK(atelier_abi_version() == 1 && strcmp(atelier_version(), EXPECTED_ATELIER_VERSION) == 0);
    for (int i = -1; i < 11; ++i)
        CHECK(atelier_error(i) && *atelier_error(i));
    CHECK(atelier_create(&config, NULL) == ATELIER_INVALID_ARGUMENT);
    CHECK(atelier_create(NULL, &p) == ATELIER_INVALID_ARGUMENT);
    CHECK(atelier_create(&config, &p) == ATELIER_ABI_MISMATCH);
    config.size = sizeof(config);
    CHECK(atelier_create(&config, &p) == ATELIER_ABI_MISMATCH);
    config.abi_version = ATELIER_ABI_VERSION;
    CHECK(atelier_create(&config, &p) == ATELIER_UNSUPPORTED_RATE);
    CHECK(atelier_reset(NULL) == ATELIER_INVALID_ARGUMENT);
    CHECK(atelier_note_off(NULL, 60) == ATELIER_INVALID_ARGUMENT);
    CHECK(atelier_process(NULL, NULL, 0, NULL, 0) == ATELIER_INVALID_ARGUMENT);
    atelier_destroy(NULL);
    CHECK(atelier_backend_available(ATELIER_SSE2) && atelier_backend_available(ATELIER_AUTO));
    CHECK(!atelier_backend_available(UINT32_MAX));
    CHECK(run(ATELIER_AUTO) == 0 && run(ATELIER_SSE2) == 0 && run(ATELIER_AVX2) == 0 && run(255) == 0);
    return 0;
}
