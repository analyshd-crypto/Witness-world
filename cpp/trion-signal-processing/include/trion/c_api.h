#pragma once

#include <stddef.h>

#ifdef _WIN32
#define TRION_SIGNAL_EXPORT __declspec(dllexport)
#else
#define TRION_SIGNAL_EXPORT __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct trion_spectral_profile {
    size_t sample_count;
    double sample_rate_hz;
    double rms_amplitude;
    double dominant_frequency_hz;
    double normalized_spectral_entropy;
    double positive_frequency_power;
    int sensor_calibration_verified;
} trion_spectral_profile;

TRION_SIGNAL_EXPORT int trion_analyze_frame(
    const double* samples,
    size_t sample_count,
    double sample_rate_hz,
    trion_spectral_profile* output,
    char* error_buffer,
    size_t error_capacity);

#ifdef __cplusplus
}
#endif
