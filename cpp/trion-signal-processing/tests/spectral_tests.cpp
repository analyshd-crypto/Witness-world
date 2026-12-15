#include "trion/spectral.hpp"

#include <cmath>
#include <cstdlib>
#include <iostream>
#include <limits>
#include <numbers>
#include <stdexcept>
#include <vector>

namespace {

void require(const bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAIL: " << message << '\n';
        std::exit(1);
    }
}

template <typename Function>
void require_invalid_argument(Function&& function, const char* message) {
    try {
        function();
    } catch (const std::invalid_argument&) {
        return;
    }
    require(false, message);
}

}  // namespace

int main() {
    using trion::signal::analyze_frame;
    constexpr std::size_t count = 64;
    constexpr double sample_rate = 128.0;
    constexpr double expected_frequency = 10.0;
    std::vector<double> sine(count);
    for (std::size_t index = 0; index < count; ++index) {
        sine[index] = 2.0 * std::sin(2.0 * std::numbers::pi * expected_frequency *
                                     static_cast<double>(index) / sample_rate);
    }
    const auto profile = analyze_frame(sine, sample_rate);
    require(profile.sample_count == count, "sample count is retained");
    require(std::abs(profile.rms_amplitude - std::sqrt(2.0)) < 1e-12,
            "RMS amplitude matches the supplied sinusoid");
    require(std::abs(profile.dominant_frequency_hz - expected_frequency) < 1e-12,
            "dominant FFT frequency matches the sinusoid");
    require(profile.normalized_spectral_entropy >= 0.0 &&
                profile.normalized_spectral_entropy <= 1.0,
            "normalized spectral entropy is bounded");
    require(profile.positive_frequency_power > 0.0, "positive-frequency power is measured");
    require(!profile.sensor_calibration_verified,
            "supplied data does not claim sensor calibration");

    std::vector<double> scaled = sine;
    for (double& sample : scaled) sample *= 7.0;
    const auto scaled_profile = analyze_frame(scaled, sample_rate);
    require(std::abs(scaled_profile.dominant_frequency_hz - profile.dominant_frequency_hz) < 1e-12,
            "amplitude scaling preserves dominant frequency");
    require(std::abs(scaled_profile.normalized_spectral_entropy -
                     profile.normalized_spectral_entropy) < 1e-12,
            "amplitude scaling preserves normalized spectral entropy");

    const auto silence = analyze_frame(std::vector<double>(count, 3.0), sample_rate);
    require(silence.rms_amplitude == 3.0, "RMS retains the observed DC level");
    require(silence.dominant_frequency_hz == 0.0 &&
                silence.normalized_spectral_entropy == 0.0,
            "DC-only frames have no positive-frequency signal");

    require_invalid_argument([&] { static_cast<void>(analyze_frame({1.0}, sample_rate)); },
                             "singleton frames are rejected");
    require_invalid_argument([&] { static_cast<void>(analyze_frame({1.0, 2.0, 3.0}, sample_rate)); },
                             "non-power-of-two frames are rejected");
    require_invalid_argument([&] { static_cast<void>(analyze_frame({1.0, 2.0}, 0.0)); },
                             "non-positive sample rates are rejected");
    require_invalid_argument([&] {
                                 static_cast<void>(analyze_frame(
                                     {1.0, std::numeric_limits<double>::infinity()}, sample_rate));
                             },
                             "non-finite sample data is rejected");

    std::cout << "C++ spectral checks passed (14 assertions). Calibration remains unverified.\n";
    return 0;
}
