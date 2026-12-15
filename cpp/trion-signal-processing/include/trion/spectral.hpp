#pragma once

#include <complex>
#include <cstddef>
#include <vector>

namespace trion::signal {

struct SpectralProfile {
    std::size_t sample_count;
    double sample_rate_hz;
    double rms_amplitude;
    double dominant_frequency_hz;
    double normalized_spectral_entropy;
    double positive_frequency_power;
    bool sensor_calibration_verified;
};

// Analyze an explicitly supplied, finite, uniformly sampled power-of-two frame.
// The output describes its spectrum only; it does not identify a sensor or source.
[[nodiscard]] SpectralProfile analyze_frame(const std::vector<double>& samples,
                                           double sample_rate_hz);

}  // namespace trion::signal
