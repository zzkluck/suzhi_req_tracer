/**
 * @file adm_alert.c
 * @brief Altitude advisory level mapping and the latched exceedance hysteresis.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * The alerting model is intentionally small and integer-only: a threshold map
 * converts pressure altitude to NONE, CAUTION or WARNING, and a separate latched
 * state machine prevents chatter around the caution band boundary.
 */
#include "adm.h"

/**
 * @brief Map a pressure altitude to a synthetic advisory level.
 * @details Pure total mapping over int32_t altitude values:
 *          - altitude_ft < 12000 ft                         -> ADM_ALERT_NONE;
 *          - 12000 ft <= altitude_ft < 15000 ft              -> ADM_ALERT_CAUTION;
 *          - altitude_ft >= 15000 ft                         -> ADM_ALERT_WARNING.
 *          The function keeps no state and does not modify its argument.
 * @param altitude_ft Pressure altitude in whole feet.
 * @return ADM_ALERT_NONE, ADM_ALERT_CAUTION or ADM_ALERT_WARNING according to the bands above.
 * @satisfies SSY-LLR-011
 */
adm_alert_level_t adm_alert_level(int32_t altitude_ft)
{
    if (altitude_ft >= ADM_ALTITUDE_WARNING_FT) {
        return ADM_ALERT_WARNING;
    }

    if (altitude_ft >= ADM_ALTITUDE_CAUTION_FT) {
        return ADM_ALERT_CAUTION;
    }

    return ADM_ALERT_NONE;
}

/**
 * @brief Upper trigger predicate of the altitude-exceedance hysteresis.
 * @details Returns true when altitude_ft is greater than or equal to the upper
 *          trigger threshold ADM_ALTITUDE_TRIGGER_FT (12000 ft), inclusive. It is
 *          a pure predicate used by adm_alert_update(); it neither changes state
 *          nor outputs an advisory level.
 * @param altitude_ft Pressure altitude in whole feet.
 * @return true when altitude_ft >= 12000 ft; false otherwise.
 * @satisfies SSY-LLR-005
 */
bool adm_alert_hysteresis_trigger(int32_t altitude_ft)
{
    return altitude_ft >= ADM_ALTITUDE_TRIGGER_FT;
}

/**
 * @brief Lower release predicate of the altitude-exceedance hysteresis.
 * @details Returns true when altitude_ft is less than or equal to the lower
 *          release threshold ADM_ALTITUDE_RELEASE_FT (11800 ft), inclusive. This
 *          200 ft band width (12000 - 11800 ft) is the synthetic hysteresis.
 *          This is a pure predicate; adm_alert_update() owns the latch state.
 * @param altitude_ft Pressure altitude in whole feet.
 * @return true when altitude_ft <= 11800 ft; false otherwise.
 */
bool adm_alert_hysteresis_release(int32_t altitude_ft)
{
    return altitude_ft <= ADM_ALTITUDE_RELEASE_FT;
}

/**
 * @brief Update the latched exceedance state and publish the resulting advisory level.
 * @details Applies the latched hysteresis state machine and maps severity:
 *          - If the latch is clear, it becomes true when altitude_ft >= 12000 ft
 *            (adm_alert_hysteresis_trigger()). Otherwise the latch stays clear.
 *          - If the latch is true, it is cleared only when altitude_ft <= 11800 ft
 *            (adm_alert_hysteresis_release()). Strictly between 11800 ft and
 *            12000 ft an already latched alert therefore remains latched; at
 *            11800 ft or below the release condition clears it.
 *          - When the latch is clear after this update, the function returns
 *            ADM_ALERT_NONE.
 *          - When the latch is true after this update, the function returns
 *            adm_alert_level(altitude_ft), except that a current mapping of
 *            ADM_ALERT_NONE is lifted to ADM_ALERT_CAUTION. This holds the
 *            advisory at CAUTION for a still-latched input strictly between
 *            11800 ft and 12000 ft; at input <= 11800 ft the release condition
 *            has already cleared the latch and the function returns NONE. For a
 *            still-latched input at 12000..14999 ft it returns CAUTION and at
 *            15000 ft or above it returns WARNING.
 *          A NULL state is rejected by returning ADM_ALERT_WARNING without any
 *          memory access (fail-safe advisory only). The function is deterministic
 *          and total for every int32_t altitude_ft and every bool latch value.
 * @param[in,out] state Hysteresis latch state; updated in place when non-NULL.
 * @param altitude_ft Pressure altitude in whole feet for this update.
 * @return The post-update advisory level: ADM_ALERT_NONE when clear, otherwise
 *         at least ADM_ALERT_CAUTION as mapped above.
 * @satisfies SSY-LLR-005, SSY-LLR-011
 */
adm_alert_level_t adm_alert_update(adm_alert_state_t *state, int32_t altitude_ft)
{
    if (state == NULL) {
        return ADM_ALERT_WARNING;
    }

    if (!state->exceedance_latched) {
        if (adm_alert_hysteresis_trigger(altitude_ft)) {
            state->exceedance_latched = true;
        } else {
            /* Still below the trigger threshold: remain clear. */
        }
    } else if (adm_alert_hysteresis_release(altitude_ft)) {
        state->exceedance_latched = false;
    } else {
        /* Latched inside the release band: stay latched. */
    }

    if (!state->exceedance_latched) {
        return ADM_ALERT_NONE;
    }

    const adm_alert_level_t mapped_level = adm_alert_level(altitude_ft);

    if (mapped_level == ADM_ALERT_NONE) {
        return ADM_ALERT_CAUTION;
    }

    return mapped_level;
}
