#pragma once

namespace piano::platform {
// Query only on the control thread. The AVX2 object is built separately.
bool avx2() noexcept;
} // namespace piano::platform
