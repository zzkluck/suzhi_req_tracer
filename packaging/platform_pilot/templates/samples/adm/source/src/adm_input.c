/**
 * @file adm_input.c
 * @brief Sample timestamp freshness, raw pressure range validation and ADC transfer.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * This module contains small, integer-only input-conditioning functions for the
 * synthetic ADM demonstration project. Every arithmetic path is deterministic
 * and free of dynamic memory or floating-point operations.
 */
#include "adm.h"

/**
 * @brief Decide whether a sample timestamp is fresh enough to process.
 * @details Forms the sample age as the unsigned 32-bit difference
 *          age_ms = now_ms - sample_ms. Subtraction modulo 2^32 handles a
 *          monotonic millisecond counter wrap, so a sample captured just before
 *          wrap remains fresh just after wrap. The sample is fresh when
 *          0 <= age_ms <= ADM_SAMPLE_MAX_AGE_MS (100 ms), inclusive; any other
 *          modular age is stale. A timestamp slightly ahead of now_ms produces
 *          a very large unsigned age and is therefore treated as stale.
 * @param now_ms Current value of the wrapping processing counter, milliseconds.
 * @param sample_ms Capture timestamp of the sample, same counter, milliseconds.
 * @return true when the modular sample age is at most 100 ms; false otherwise.
 * @satisfies SSY-LLR-001
 */
bool adm_timestamp_is_fresh(uint32_t now_ms, uint32_t sample_ms)
{
    const uint32_t age_ms = now_ms - sample_ms;

    return age_ms <= ADM_SAMPLE_MAX_AGE_MS;
}

/**
 * @brief Check that a raw pressure ADC code lies in the plausible closed range.
 * @details The raw code is tested as a signed 32-bit integer before any scaling,
 *          truncation or transfer-curve conversion. Exactly the codes from 400
 *          through 3800 counts inclusive are accepted. Codes below 400 counts or
 *          above 3800 counts are rejected.
 * @param raw_counts Raw pressure ADC code to validate, in counts.
 * @return true when ADM_PRESSURE_RAW_MIN_COUNTS <= raw_counts <=
 *         ADM_PRESSURE_RAW_MAX_COUNTS (400..3800 counts inclusive); false otherwise.
 * @satisfies SSY-LLR-002
 */
bool adm_pressure_raw_in_range(int32_t raw_counts)
{
    return (raw_counts >= ADM_PRESSURE_RAW_MIN_COUNTS) &&
           (raw_counts <= ADM_PRESSURE_RAW_MAX_COUNTS);
}

/**
 * @brief Convert a raw ratiometric pressure ADC code to pascals.
 * @details Synthetic transfer curve used only to feed the ISA conversion in this
 *          demo: 0 counts maps to 0 Pa and 4095 counts maps to 120000 Pa. The
 *          integer result is rounded to the nearest pascal, with half values
 *          rounded upward. Inputs outside 0..4095 counts are clamped to that
 *          range so the helper is total; the caller is responsible for the
 *          electrical plausibility check on the raw code.
 * @param raw_counts Raw ADC code, nominally 0..4095 counts.
 * @return Pressure in pascals, in the range 0..120000 Pa.
 */
uint32_t adm_raw_counts_to_pressure_pa(int32_t raw_counts)
{
    int32_t bounded_counts = raw_counts;

    if (bounded_counts < INT32_C(0)) {
        bounded_counts = INT32_C(0);
    } else if (bounded_counts > ADM_ADC_FULL_SCALE_COUNTS) {
        bounded_counts = ADM_ADC_FULL_SCALE_COUNTS;
    } else {
        /* Value already within the ADC full-scale range. */
    }

    const uint64_t numerator =
        ((uint64_t)(uint32_t)bounded_counts * (uint64_t)ADM_ADC_FULL_SCALE_PRESSURE_PA) +
        ((uint64_t)ADM_ADC_FULL_SCALE_COUNTS / UINT64_C(2));

    return (uint32_t)(numerator / (uint64_t)ADM_ADC_FULL_SCALE_COUNTS);
}
