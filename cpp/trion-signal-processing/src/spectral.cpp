#include "trion/spectral.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <numbers>
#include <stdexcept>
#include <string>

namespace trion::signal {
namespace {

[[nodiscard]] bool is_power_of_two(const std::size_t value) noexcept {
    return value >= 2 && (value & (value - 1)) == 0;
}

void fft(std::vector<std::complex<double>>& values) {
    const std::size_t count = values.size();
    for (std::size_t index = 1, reversed = 0; index < count; ++index) {
        std::size_t mask = count >> 1;
        while ((reversed & mask) != 0) {
            reversed ^= mask;
            mask >>= 1;
        }
        reversed ^= mask;
        if (index < reversed) {
            std::swap(values[index], values[reversed]);
        }
    }

    for (std::size_t width = 2; width <= count; width <<= 1) {
        const double angle = -2.0 * std::numbers::pi / static_cast<double>(width);
        const std::complex<double> step(std::cos(angle), std::sin(angle));
        const std::size_t half = width >> 1;
        for (std::size_t offset = 0; offset < count; offset += width) {
            std::complex<double> rotation(1.0, 0.0);
            for (std::size_t index = 0; index < half; ++index) {
                const auto even = values[offset + index];
                const auto odd = values[offset + index + half] * rotation;
                values[offset + index] = even + odd;
                values[offset + index + half] = even - odd;
                rotation *= step;
            }
        }
        if (width == count) {
            break;  // avoid unsigned overflow when doubling the final stage
        }
    }
}

}  // namespace

SpectralProfile analyze_frame(const std::vector<double>& samples,
                              const double sample_rate_hz) {
    if (!std::isfinite(sample_rate_hz) || sample_rate_hz <= 0.0) {
        throw std::invalid_argument("sample_rate_hz must be finite and positive");
    }
    if (!is_power_of_two(samples.size())) {
        throw std::invalid_argument("sample_count must be a power of two of at least 2");
    }
    if (samples.size() > (1U << 20U)) {
        throw std::invalid_argument("sample_count exceeds the configured one-megasample frame limit");
    }

    double sum = 0.0;
    double sum_squares = 0.0;
    for (const double sample : samples) {
        if (!std::isfinite(sample)) {
            throw std::invalid_argument("samples must contain only finite values");
        }
        sum += sample;
        sum_squares += sample * sample;
        if (!std::isfinite(sum) || !std::isfinite(sum_squares)) {
            throw std::invalid_argument("sample frame exceeds the finite numeric range");
        }
    }

    const std::size_t count = samples.size();
    const double mean = sum / static_cast<double>(count);
    const double rms = std::sqrt(sum_squares / static_cast<double>(count));
    std::vector<std::complex<double>> spectrum(count);
    for (std::size_t index = 0; index < count; ++index) {
        const double window = 0.5 * (1.0 - std::cos(
            2.0 * std::numbers::pi * static_cast<double>(index) /
            static_cast<double>(count - 1)));
        spectrum[index] = std::complex<double>((samples[index] - mean) * window, 0.0);
    }
    fft(spectrum);

    const std::size_t last_positive_bin = count / 2;
    std::vector<double> powers;
    powers.reserve(last_positive_bin);
    std::size_t dominant_bin = 0;
    double dominant_power = 0.0;
    double total_power = 0.0;
    for (std::size_t bin = 1; bin <= last_positive_bin; ++bin) {
        const double power = std::norm(spectrum[bin]);
        if (!std::isfinite(power) || power < 0.0 || !std::isfinite(total_power + power)) {
            throw std::invalid_argument("spectral power exceeds the finite numeric range");
        }
        powers.push_back(power);
        total_power += power;
        if (power > dominant_power) {
            dominant_power = power;
            dominant_bin = bin;
        }
    }

    double entropy = 0.0;
    if (total_power > 0.0 && powers.size() > 1) {
        for (const double power : powers) {
            if (power > 0.0) {
                const double probability = power / total_power;
                entropy -= probability * std::log2(probability);
            }
        }
        entropy /= std::log2(static_cast<double>(powers.size()));
    }

    const double dominant_frequency = dominant_bin == 0
        ? 0.0
        : static_cast<double>(dominant_bin) * sample_rate_hz / static_cast<double>(count);
    return SpectralProfile{
        .sample_count = count,
        .sample_rate_hz = sample_rate_hz,
        .rms_amplitude = rms,
        .dominant_frequency_hz = dominant_frequency,
        .normalized_spectral_entropy = std::clamp(entropy, 0.0, 1.0),
        .positive_frequency_power = total_power,
        .sensor_calibration_verified = false,
    };
}

}  // namespace trion::signal
