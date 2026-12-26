#include "atelier/atelier.h"
#include "atelier/piano.h"
#include "parameters/controls.h"
#include <cstddef>
#include <new>

using piano::Backend;
using piano::parameters::encoding;
using piano::parameters::lookup;
static_assert(sizeof(atelier_event) == 16 && sizeof(atelier_config) == 16);
static_assert(sizeof(atelier_state) == 56 && offsetof(atelier_state, frames) == 40);
static_assert(sizeof(atelier_parameter_info) == 16);
static_assert(ATELIER_GAIN == 1 && ATELIER_BRIGHTNESS == 2 && ATELIER_RESONANCE == 3 &&
              ATELIER_ROOM == 4 && ATELIER_DYNAMICS == 5 && ATELIER_PLATE == 6);
static_assert(ATELIER_AUTO == int(Backend::Auto) && ATELIER_SSE2 == int(Backend::SSE2) &&
              ATELIER_AVX2 == int(Backend::AVX2));

struct atelier_engine {
    piano::Piano model;
    uint64_t frames{}, events{};
    atelier_engine(uint32_t rate, uint32_t backend) : model(int(rate), Backend(backend)) {}
};

namespace {
bool rateSupported(uint32_t hz) noexcept { return hz >= 44100 && hz <= 96000; }
bool controller(uint32_t id) noexcept {
    return id == 64 || id == 66 || id == 67 || id == 120 || id == 121 || id == 123;
}
bool midiValue(float v) noexcept {
    const auto bits = encoding(v);
    return !bits || (bits >= encoding(1.f) && bits <= encoding(127.f) && float(int(v)) == v);
}

atelier_status validate(const atelier_event &event) noexcept {
    const auto id = event.id;
    const float v = event.value;
    switch (event.type) {
    case ATELIER_NOTE_ON:
        if (id >= 21 && id <= 108 && midiValue(v))
            return ATELIER_OK;
        break;
    case ATELIER_NOTE_OFF:
        if (id >= 21 && id <= 108 && encoding(v) == 0)
            return ATELIER_OK;
        break;
    case ATELIER_CONTROL:
        if (controller(id) && midiValue(v))
            return ATELIER_OK;
        break;
    case ATELIER_PARAMETER: {
        const auto *spec = lookup(id);
        return spec && spec->valid(v) ? ATELIER_OK : ATELIER_INVALID_PARAMETER;
    }
    }
    return ATELIER_INVALID_EVENT;
}

void dispatch(piano::Piano &p, const atelier_event &event) {
    switch (event.type) {
    case ATELIER_NOTE_ON: p.noteOn(int(event.id), int(event.value)); break;
    case ATELIER_NOTE_OFF: p.noteOff(int(event.id)); break;
    case ATELIER_CONTROL: p.control(int(event.id), int(event.value)); break;
    case ATELIER_PARAMETER: {
        auto params = p.params();
        params.*lookup(event.id)->field = event.value;
        p.setParams(params);
        break;
    }
    }
}

atelier_status immediate(atelier_engine *e, const atelier_event &event) noexcept {
    if (!e)
        return ATELIER_INVALID_ARGUMENT;
    const auto result = validate(event);
    if (result != ATELIER_OK)
        return result;
    try {
        dispatch(e->model, event);
        ++e->events;
        return ATELIER_OK;
    } catch (...) {
        return ATELIER_INTERNAL_ERROR;
    }
}
} // namespace

extern "C" {
uint32_t ATELIER_CALL atelier_abi_version() { return ATELIER_ABI_VERSION; }
const char *ATELIER_CALL atelier_version() { return ATELIER_VERSION_TEXT; }
const char *ATELIER_CALL atelier_error(atelier_status status) {
    switch (status) {
    case ATELIER_OK: return "OK";
    case ATELIER_INVALID_ARGUMENT: return "Invalid argument";
    case ATELIER_ABI_MISMATCH: return "Unsupported ABI version or structure size";
    case ATELIER_UNSUPPORTED_RATE: return "Sample rate must be 44100..96000 Hz";
    case ATELIER_UNSUPPORTED_BACKEND: return "Unavailable CPU backend";
    case ATELIER_INVALID_EVENT: return "Invalid event, value or offset";
    case ATELIER_INVALID_PARAMETER: return "Invalid parameter or value";
    case ATELIER_LIMIT_EXCEEDED: return "Too many frames or events";
    case ATELIER_OUT_OF_MEMORY: return "Out of memory";
    case ATELIER_INTERNAL_ERROR: return "Internal error";
    default: return "Unknown status";
    }
}
int32_t ATELIER_CALL atelier_backend_available(uint32_t backend) {
    return backend <= ATELIER_AVX2 && piano::available(Backend(backend));
}
atelier_status ATELIER_CALL atelier_describe_parameter(uint32_t id, atelier_parameter_info *info) {
    if (!info)
        return ATELIER_INVALID_ARGUMENT;
    if (info->size < sizeof(*info))
        return ATELIER_ABI_MISMATCH;
    const auto *spec = lookup(id);
    if (!spec)
        return ATELIER_INVALID_PARAMETER;
    *info = {sizeof(*info), spec->min, spec->max, spec->initial()};
    return ATELIER_OK;
}
atelier_status ATELIER_CALL atelier_create(const atelier_config *config, atelier_engine **out) {
    if (!out)
        return ATELIER_INVALID_ARGUMENT;
    *out = nullptr;
    if (!config)
        return ATELIER_INVALID_ARGUMENT;
    if (config->size < sizeof(*config) || config->abi_version != ATELIER_ABI_VERSION)
        return ATELIER_ABI_MISMATCH;
    if (!rateSupported(config->sample_rate))
        return ATELIER_UNSUPPORTED_RATE;
    if (!atelier_backend_available(config->backend))
        return ATELIER_UNSUPPORTED_BACKEND;
    try {
        *out = new atelier_engine(config->sample_rate, config->backend);
        return ATELIER_OK;
    } catch (const std::bad_alloc &) {
        return ATELIER_OUT_OF_MEMORY;
    } catch (...) {
        return ATELIER_INTERNAL_ERROR;
    }
}
void ATELIER_CALL atelier_destroy(atelier_engine *engine) { delete engine; }
atelier_status ATELIER_CALL atelier_set_sample_rate(atelier_engine *e, uint32_t rate) {
    if (!e)
        return ATELIER_INVALID_ARGUMENT;
    if (!rateSupported(rate))
        return ATELIER_UNSUPPORTED_RATE;
    try {
        e->model.setSampleRate(int(rate));
        e->frames = e->events = 0;
        return ATELIER_OK;
    } catch (const std::bad_alloc &) {
        return ATELIER_OUT_OF_MEMORY;
    } catch (...) {
        return ATELIER_INTERNAL_ERROR;
    }
}
atelier_status ATELIER_CALL atelier_reset(atelier_engine *e) {
    if (!e)
        return ATELIER_INVALID_ARGUMENT;
    try {
        e->model.reset();
        e->frames = e->events = 0;
        return ATELIER_OK;
    } catch (...) {
        return ATELIER_INTERNAL_ERROR;
    }
}
atelier_status ATELIER_CALL atelier_get_state(const atelier_engine *e, atelier_state *s) {
    if (!e || !s)
        return ATELIER_INVALID_ARGUMENT;
    if (s->size < sizeof(*s))
        return ATELIER_ABI_MISMATCH;
    const auto d = e->model.diagnostics();
    *s = {sizeof(*s), uint32_t(d.sampleRate), uint32_t(d.backend), d.held, d.latched, d.sustain,
          d.rail, d.sostenuto, d.soft, 0, e->frames, e->events};
    return ATELIER_OK;
}
atelier_status ATELIER_CALL atelier_get_parameter(const atelier_engine *e, uint32_t id, float *v) {
    if (!e || !v)
        return ATELIER_INVALID_ARGUMENT;
    const auto *spec = lookup(id);
    if (!spec)
        return ATELIER_INVALID_PARAMETER;
    *v = e->model.params().*spec->field;
    return ATELIER_OK;
}
atelier_status ATELIER_CALL atelier_set_parameter(atelier_engine *e, uint32_t id, float v) {
    return immediate(e, {0, ATELIER_PARAMETER, id, v});
}
atelier_status ATELIER_CALL atelier_note_on(atelier_engine *e, uint32_t key, uint32_t v) {
    return immediate(e, {0, ATELIER_NOTE_ON, key, float(v)});
}
atelier_status ATELIER_CALL atelier_note_off(atelier_engine *e, uint32_t key) {
    return immediate(e, {0, ATELIER_NOTE_OFF, key, 0});
}
atelier_status ATELIER_CALL atelier_control(atelier_engine *e, uint32_t cc, uint32_t v) {
    return immediate(e, {0, ATELIER_CONTROL, cc, float(v)});
}
atelier_status ATELIER_CALL atelier_process(atelier_engine *e, float *out, uint32_t frames,
                                           const atelier_event *events, uint32_t count) {
    if (!e || (frames && !out) || (count && !events))
        return ATELIER_INVALID_ARGUMENT;
    if (frames > ATELIER_MAX_FRAMES || count > ATELIER_MAX_EVENTS)
        return ATELIER_LIMIT_EXCEEDED;
    for (uint32_t i = 0; i < count; ++i) {
        const auto &ev = events[i];
        if (ev.offset >= frames || (i && ev.offset < events[i - 1].offset))
            return ATELIER_INVALID_EVENT;
        const auto result = validate(ev);
        if (result != ATELIER_OK)
            return result;
    }
    try {
        uint32_t pos = 0;
        for (uint32_t i = 0; i < count; ++i) {
            const auto &ev = events[i];
            if (ev.offset > pos)
                e->model.render(out + 2 * pos, int(ev.offset - pos));
            dispatch(e->model, ev);
            pos = ev.offset;
        }
        if (frames > pos)
            e->model.render(out + 2 * pos, int(frames - pos));
        e->frames += frames;
        e->events += count;
        return ATELIER_OK;
    } catch (...) {
        return ATELIER_INTERNAL_ERROR;
    }
}
} // extern "C"
