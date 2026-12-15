#include "trion/c_api.h"

#include "trion/spectral.hpp"

#include <algorithm>
#include <cstring>
#include <exception>
#include <string>
#include <vector>

namespace {

void copy_error(const char* message, char* output, const size_t capacity) noexcept {
    if (output == nullptr || capacity == 0) {
        return;
    }
    const size_t length = std::min(std::strlen(message), capacity - 1);
    std::memcpy(output, message, length);
    output[length] = '\0';
}

}  // namespace

extern "C" int trion_analyze_frame(
    const double* samples,
    const size_t sample_count,
    const double sample_rate_hz,
    trion_spectral_profile* output,
    char* error_buffer,
    const size_t error_capacity) {
    if (output == nullptr || samples == nullptr) {
        copy_error("samples and output are required", error_buffer, error_capacity);
        return 1;
    }
    if (sample_count < 2 || sample_count > (1U << 20U)) {
        copy_error("sample_count must be between 2 and 1048576", error_buffer, error_capacity);
        return 1;
    }

    try {
        const std::vector<double> frame(samples, samples + sample_count);
        const auto profile = trion::signal::analyze_frame(frame, sample_rate_hz);
        *output = trion_spectral_profile{
            .sample_count = profile.sample_count,
            .sample_rate_hz = profile.sample_rate_hz,
            .rms_amplitude = profile.rms_amplitude,
            .dominant_frequency_hz = profile.dominant_frequency_hz,
            .normalized_spectral_entropy = profile.normalized_spectral_entropy,
            .positive_frequency_power = profile.positive_frequency_power,
            .sensor_calibration_verified = profile.sensor_calibration_verified ? 1 : 0,
        };
        if (error_buffer != nullptr && error_capacity > 0) {
            error_buffer[0] = '\0';
        }
        return 0;
    } catch (const std::exception& error) {
        copy_error(error.what(), error_buffer, error_capacity);
        return 1;
    } catch (...) {
        copy_error("unexpected signal-processing failure", error_buffer, error_capacity);
        return 1;
    }
}
