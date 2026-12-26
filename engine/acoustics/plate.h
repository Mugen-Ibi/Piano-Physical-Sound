#pragma once
#include "acoustics/radiation.h"

namespace piano::acoustics {
// The precomputed plate is decoded once. No work is deferred until playback.
Radiation plate(int rate);
} // namespace piano::acoustics
