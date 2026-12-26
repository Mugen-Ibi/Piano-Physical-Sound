/* Atelier physical piano. The shared ABI uses only native fixed-width scalar
 * types, pointers and buffers owned by the caller. Requires C11 or C++.
 * One owner at a time per instance, including queries. Distinct instances
 * can be used concurrently. No global initialization or audio device. */
#ifndef ATELIER_C_API_H
#define ATELIER_C_API_H
#include <stdint.h>

#if defined(_WIN32)
# define ATELIER_CALL __cdecl
# if defined(ATELIER_BUILD_DLL)
#  define ATELIER_API __declspec(dllexport)
# elif defined(ATELIER_STATIC)
#  define ATELIER_API
# else
#  define ATELIER_API __declspec(dllimport)
# endif
#else
# define ATELIER_CALL
# if defined(__GNUC__) && !defined(ATELIER_STATIC)
#  define ATELIER_API __attribute__((visibility("default")))
# else
#  define ATELIER_API
# endif
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define ATELIER_ABI_VERSION 1u
#define ATELIER_MAX_FRAMES 1048576u
#define ATELIER_MAX_EVENTS 4096u
typedef struct atelier_engine atelier_engine;
typedef int32_t atelier_status;
enum {
    ATELIER_OK = 0, ATELIER_INVALID_ARGUMENT = 1, ATELIER_ABI_MISMATCH = 2,
    ATELIER_UNSUPPORTED_RATE = 3, ATELIER_UNSUPPORTED_BACKEND = 4,
    ATELIER_INVALID_EVENT = 5, ATELIER_INVALID_PARAMETER = 6,
    ATELIER_LIMIT_EXCEEDED = 7, ATELIER_OUT_OF_MEMORY = 8, ATELIER_INTERNAL_ERROR = 9
};
enum { ATELIER_AUTO = 0, ATELIER_SSE2 = 1, ATELIER_AVX2 = 2 };
enum { ATELIER_NOTE_ON = 1, ATELIER_NOTE_OFF = 2, ATELIER_CONTROL = 3, ATELIER_PARAMETER = 4 };
enum {
    ATELIER_GAIN = 1, ATELIER_BRIGHTNESS = 2, ATELIER_RESONANCE = 3,
    ATELIER_ROOM = 4, ATELIER_DYNAMICS = 5, ATELIER_PLATE = 6
};

typedef struct atelier_config {
    uint32_t size;             /* sizeof(atelier_config) */
    uint32_t abi_version;      /* ATELIER_ABI_VERSION */
    uint32_t sample_rate;      /* 44100..96000 Hz */
    uint32_t backend;          /* AUTO, SSE2 or AVX2 */
} atelier_config;

/* ABI 1 keeps a fixed 16-byte event stride. Integer-valued velocities and
 * controllers, 0..127. Velocity 0 releases the note. NOTE_OFF takes value 0.
 * CONTROL accepts only CC 64, 66, 67, 120, 121 and 123. */
typedef struct atelier_event {
    uint32_t offset;           /* zero-based frame within the next buffer */
    uint32_t type;
    uint32_t id;               /* MIDI key 21..108, CC number or parameter ID */
    float value;
} atelier_event;

typedef struct atelier_parameter_info {
    uint32_t size;             /* initialize before calling */
    float minimum;
    float maximum;
    float initial;
} atelier_parameter_info;

typedef struct atelier_state {
    uint32_t size;             /* initialize before calling */
    uint32_t sample_rate;
    uint32_t backend;          /* resolved at construction */
    uint32_t held_keys;
    uint32_t latched_keys;
    float sustain;             /* target, 0..1 */
    float rail;                /* physical damper rail position, 0..1 */
    float sostenuto;
    float soft;
    uint32_t reserved;
    uint64_t frames;           /* since explicit reset or sample rate change */
    uint64_t events;           /* accepted immediate and scheduled events */
} atelier_state;

/* String results are immutable library-owned ASCII, valid until unload. */
ATELIER_API uint32_t ATELIER_CALL atelier_abi_version(void);
ATELIER_API const char *ATELIER_CALL atelier_version(void);
ATELIER_API const char *ATELIER_CALL atelier_error(atelier_status status);
ATELIER_API int32_t ATELIER_CALL atelier_backend_available(uint32_t backend);
ATELIER_API atelier_status ATELIER_CALL atelier_describe_parameter(uint32_t id, atelier_parameter_info *info);

/* Control thread. Creation writes NULL on failure. Destroy accepts NULL.
 * Successful rate changes reset energy, pedals and counters, retaining the
 * parameter targets and backend. On error the engine remains usable. */
ATELIER_API atelier_status ATELIER_CALL atelier_create(const atelier_config *config, atelier_engine **out);
ATELIER_API void ATELIER_CALL atelier_destroy(atelier_engine *engine);
ATELIER_API atelier_status ATELIER_CALL atelier_set_sample_rate(atelier_engine *engine, uint32_t rate);

/* Audio thread. Reset retains all parameter targets. The query returns the
 * target, not the instantaneous level of any smoothing stage. */
ATELIER_API atelier_status ATELIER_CALL atelier_reset(atelier_engine *engine);
ATELIER_API atelier_status ATELIER_CALL atelier_get_state(const atelier_engine *engine, atelier_state *state);
ATELIER_API atelier_status ATELIER_CALL atelier_get_parameter(const atelier_engine *engine, uint32_t id, float *value);
ATELIER_API atelier_status ATELIER_CALL atelier_set_parameter(atelier_engine *engine, uint32_t id, float value);
ATELIER_API atelier_status ATELIER_CALL atelier_note_on(atelier_engine *engine, uint32_t key, uint32_t velocity);
ATELIER_API atelier_status ATELIER_CALL atelier_note_off(atelier_engine *engine, uint32_t key);
ATELIER_API atelier_status ATELIER_CALL atelier_control(atelier_engine *engine, uint32_t cc, uint32_t value);

/* Live and offline. Overwrite 2*frames floats (L,R). Events and output must
 * not overlap. No retained pointers. Events in nondecreasing order with
 * offset < frames, applied before that frame in caller order. A validation
 * failure leaves state and output unchanged. Zero frames require zero events.
 * Null pointers are allowed for empty spans. Split longer renders into calls. */
ATELIER_API atelier_status ATELIER_CALL atelier_process(atelier_engine *engine, float *stereo, uint32_t frames,
                                                       const atelier_event *events, uint32_t count);

#ifdef __cplusplus
}
#endif
#endif
