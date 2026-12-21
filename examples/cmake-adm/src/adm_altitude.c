/**
 * @file adm_altitude.c
 * @brief ISA pressure-altitude lookup, vertical-speed limiting and the altitude step.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * The synthetic ADM demo maps static pressure to pressure altitude with a small
 * integer interpolation table, then prevents the published altitude from moving
 * faster than the vertical-speed limit. The table is an illustrative ISA-1976
 * lower-atmosphere model, not a certified air-data algorithm.
 *
 * Table construction (all values rounded to the nearest whole pascal):
 *   - P0 = 101325 Pa, T0 = 288.15 K, L0 = 0.0065 K/m, g0 = 9.80665 m/s^2,
 *     R = 287.05287 J/(kg*K), troposphere top 11000 m, T11 = 216.65 K.
 *   - Below 11000 m: P = P0 * (1 - L0*h/T0)^(g0/(R*L0)).
 *   - From 11000 m upward: P = P11 * exp(-g0*(h-11000)/(R*T11)).
 *   - Geopotential height h = altitude_ft * 0.3048 m.
 * The anchors run from -1000 ft to 50000 ft in 1000 ft steps (52 entries).
 */
#include "adm.h"

/**
 * @brief ISA pressure anchors in pascals, indexed by ascending altitude.
 * @details Index i corresponds to altitude ADM_ISA_TABLE_MIN_ALT_FT + i * 1000 ft.
 *          The sequence is strictly decreasing; values are generated from the
 *          ISA-1976 formulas recorded in the file header and rounded to 1 Pa.
 */
static const uint32_t k_isa_pressure_pa[ADM_ISA_TABLE_POINTS] = {
    UINT32_C(105041), UINT32_C(101325), UINT32_C(97717), UINT32_C(94213),
    UINT32_C(90812),  UINT32_C(87511),  UINT32_C(84307), UINT32_C(81200),
    UINT32_C(78185),  UINT32_C(75262),  UINT32_C(72428), UINT32_C(69682),
    UINT32_C(67020),  UINT32_C(64441),  UINT32_C(61943), UINT32_C(59524),
    UINT32_C(57182),  UINT32_C(54915),  UINT32_C(52722), UINT32_C(50600),
    UINT32_C(48548),  UINT32_C(46563),  UINT32_C(44645), UINT32_C(42791),
    UINT32_C(41001),  UINT32_C(39271),  UINT32_C(37601), UINT32_C(35989),
    UINT32_C(34433),  UINT32_C(32932),  UINT32_C(31485), UINT32_C(30090),
    UINT32_C(28745),  UINT32_C(27449),  UINT32_C(26201), UINT32_C(24999),
    UINT32_C(23842),  UINT32_C(22729),  UINT32_C(21663), UINT32_C(20646),
    UINT32_C(19677),  UINT32_C(18754),  UINT32_C(17874), UINT32_C(17035),
    UINT32_C(16236),  UINT32_C(15474),  UINT32_C(14748), UINT32_C(14056),
    UINT32_C(13396),  UINT32_C(12767),  UINT32_C(12168), UINT32_C(11597)
};

/**
 * @brief Convert static pressure in pascals to pressure altitude in feet.
 * @details The ISA-1976 lookup table in this file has one anchor every 1000 ft
 *          from -1000 ft through 50000 ft (52 anchors, pressures rounded to 1 Pa).
 *          The result is defined in three regions:
 *          - pressure_pa >= table[0] (the -1000 ft anchor, 105041 Pa): the
 *            result saturates to -1000 ft;
 *          - pressure_pa <= table[51] (the 50000 ft anchor, 11597 Pa): the
 *            result saturates to 50000 ft;
 *          - otherwise: locate the adjacent anchors whose pressures bracket
 *            pressure_pa and linearly interpolate in pressure,
 *            altitude = lower_anchor_altitude +
 *                       (P_lower_anchor - pressure_pa) * 1000 / (P_lower_anchor - P_upper_anchor),
 *            rounding the fractional feet to the nearest whole foot with exact
 *            halves rounded upward. The function is total over all uint32_t
 *            inputs and never wraps or overflows: intermediates use 64 bits.
 *          Integer inputs equal to an interior anchor pressure return that
 *          anchor's altitude exactly.
 * @param pressure_pa Static pressure input, whole pascals, any uint32_t value.
 * @return Pressure altitude in whole feet, in the closed range -1000..50000 ft.
 * @satisfies SSY-LLR-003
 */
int32_t adm_pressure_to_altitude_ft(uint32_t pressure_pa)
{
    const size_t last = (size_t)ADM_ISA_TABLE_POINTS - (size_t)1u;

    if (pressure_pa >= k_isa_pressure_pa[0]) {
        return ADM_ISA_TABLE_MIN_ALT_FT;
    }

    if (pressure_pa <= k_isa_pressure_pa[last]) {
        return ADM_ISA_TABLE_MAX_ALT_FT;
    }

    size_t lower = 0u;

    while ((lower < last) && (pressure_pa < k_isa_pressure_pa[lower + 1u])) {
        ++lower;
    }

    const uint32_t p_at_or_below = k_isa_pressure_pa[lower];
    const uint32_t p_below = k_isa_pressure_pa[lower + 1u];
    const uint32_t delta_p = p_at_or_below - pressure_pa;
    const uint32_t span_p = p_at_or_below - p_below;
    const uint64_t rounded_numerator =
        ((uint64_t)delta_p * (uint64_t)(uint32_t)ADM_ISA_TABLE_STEP_FT) +
        ((uint64_t)span_p / UINT64_C(2));
    const uint32_t offset_ft = (uint32_t)(rounded_numerator / (uint64_t)span_p);

    return ADM_ISA_TABLE_MIN_ALT_FT +
           (int32_t)(lower * (size_t)ADM_ISA_TABLE_STEP_FT) +
           (int32_t)offset_ft;
}

/**
 * @brief Saturate a requested vertical speed to the symmetric operating limit.
 * @details The synthetic limit is +/- ADM_MAX_VERTICAL_SPEED_FPM, i.e. +/- 6000
 *          ft/min. Values inside the closed interval [-6000, +6000] ft/min are
 *          returned unchanged; larger magnitudes are clipped to the matching
 *          boundary. INT32_MIN and INT32_MAX are handled without negation, so
 *          the function is total over int32_t.
 * @param requested_fpm Requested vertical speed in whole feet per minute.
 * @return The requested value limited to the closed interval [-6000, +6000] ft/min.
 * @satisfies SSY-LLR-004
 */
int32_t adm_altitude_rate_limit(int32_t requested_fpm)
{
    if (requested_fpm > ADM_MAX_VERTICAL_SPEED_FPM) {
        return ADM_MAX_VERTICAL_SPEED_FPM;
    }

    if (requested_fpm < -ADM_MAX_VERTICAL_SPEED_FPM) {
        return -ADM_MAX_VERTICAL_SPEED_FPM;
    }

    return requested_fpm;
}

/**
 * @brief Process one raw pressure sample into a rate-limited altitude and vertical speed.
 * @details This is the integrating altitude step of the synthetic ADM monitor.
 *          It validates the raw code with adm_pressure_raw_in_range(), converts
 *          it to pascals with adm_raw_counts_to_pressure_pa(), resolves the
 *          target pressure altitude with adm_pressure_to_altitude_ft(), and then
 *          limits how quickly the published altitude may approach that target:
 *          - First accepted sample: load the target altitude directly, publish
 *            vertical_speed_fpm = 0 and rate_limited = false, store the timestamp
 *            and return true.
 *          - Later accepted samples: let dt_ms be the unsigned 32-bit difference
 *            timestamp_ms - state->last_timestamp_ms (wrap-aware). Let
 *            delta = target_altitude - state->altitude_ft. The largest change
 *            allowed this cycle is floor(6000 * dt_ms / 60000) ft, i.e. the
 *            equivalent of 6000 ft/min for dt_ms; for dt_ms == 0 it is 0 ft.
 *            If delta exceeds that magnitude, only the allowed boundary amount
 *            is applied and rate_limited is true; otherwise the target is reached
 *            exactly and rate_limited is false. The new output altitude is the
 *            previous output altitude plus the applied change. For dt_ms > 0 the
 *            published vertical_speed_fpm is the actual applied change converted
 *            to ft/min, rounded to the nearest whole ft/min with exact halves
 *            away from zero, and passed through adm_altitude_rate_limit(); for
 *            dt_ms == 0 it is 0 ft/min. State timestamp and altitude are then
 *            updated and true is returned.
 *          - Invalid inputs: if state or output is NULL, or the raw code is
 *            outside 400..3800 counts, return false without modifying state or
 *            output.
 *          All intermediates are 64-bit where needed, so wrap of dt_ms, large
 *          timestamp gaps and extreme requested rates cannot overflow the
 *          arithmetic or produce a published altitude change beyond the limit.
 * @param[in,out] state Persistent altitude state; initialized fields must be
 *                      zero/false before the first sample.
 * @param timestamp_ms Capture timestamp of this sample on the wrapping counter, ms.
 * @param pressure_counts Raw pressure ADC code for this sample, in counts.
 * @param[out] output Receives the accepted step's altitude, vertical speed and
 *                    rate-limited indication. Ignored when the function returns false.
 * @return true when the sample was accepted and output was produced; false on a
 *         NULL pointer or out-of-range raw code.
 * @satisfies SSY-LLR-003
 * @satisfies SSY-LLR-004
 */
bool adm_altitude_step(adm_altitude_state_t *state, uint32_t timestamp_ms,
                       int32_t pressure_counts, adm_altitude_output_t *output)
{
    if ((state == NULL) || (output == NULL)) {
        return false;
    }

    if (!adm_pressure_raw_in_range(pressure_counts)) {
        return false;
    }

    const uint32_t pressure_pa = adm_raw_counts_to_pressure_pa(pressure_counts);
    const int32_t target_altitude_ft = adm_pressure_to_altitude_ft(pressure_pa);

    if (!state->initialized) {
        state->initialized = true;
        state->last_timestamp_ms = timestamp_ms;
        state->altitude_ft = target_altitude_ft;
        output->altitude_ft = target_altitude_ft;
        output->vertical_speed_fpm = INT32_C(0);
        output->rate_limited = false;
        return true;
    }

    const uint32_t dt_ms = timestamp_ms - state->last_timestamp_ms;
    const int64_t delta_ft = (int64_t)target_altitude_ft - (int64_t)state->altitude_ft;
    int64_t allowed_ft = INT64_C(0);

    if (dt_ms > UINT32_C(0)) {
        allowed_ft = ((int64_t)ADM_MAX_VERTICAL_SPEED_FPM * (int64_t)dt_ms) / INT64_C(60000);
    } else {
        /* No elapsed time: no altitude movement is allowed this cycle. */
    }

    int64_t applied_ft = delta_ft;

    if (applied_ft > allowed_ft) {
        applied_ft = allowed_ft;
    } else if (applied_ft < -allowed_ft) {
        applied_ft = -allowed_ft;
    } else {
        /* Requested altitude change lies inside the permitted band. */
    }

    const bool rate_limited = (applied_ft != delta_ft);
    int32_t vertical_speed_fpm = INT32_C(0);

    if (dt_ms > UINT32_C(0)) {
        const int64_t dt = (int64_t)dt_ms;
        const int64_t rate_numerator = applied_ft * INT64_C(60000);
        int64_t rounded_fpm;

        if (rate_numerator >= INT64_C(0)) {
            rounded_fpm = (rate_numerator + (dt / INT64_C(2))) / dt;
        } else {
            rounded_fpm = -((-rate_numerator + (dt / INT64_C(2))) / dt);
        }

        /* |rounded_fpm| <= 6000 is guaranteed by the applied_ft bound above. */
        vertical_speed_fpm = adm_altitude_rate_limit((int32_t)rounded_fpm);
    } else {
        /* dt_ms == 0 keeps the altitude unchanged and reports 0 ft/min. */
    }

    const int64_t new_altitude_ft = (int64_t)state->altitude_ft + applied_ft;

    state->last_timestamp_ms = timestamp_ms;
    state->altitude_ft = (int32_t)new_altitude_ft;
    output->altitude_ft = state->altitude_ft;
    output->vertical_speed_fpm = vertical_speed_fpm;
    output->rate_limited = rate_limited;
    return true;
}
