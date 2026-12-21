/**
 * @file adm_health.c
 * @brief Fault-counter saturation, fault latching and five-cycle health recovery.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * The synthetic health manager is a small debounce/hysteresis state machine:
 * consecutive invalid cycles increment an 8-bit saturating fault counter, the
 * fault latches once a threshold is reached, and clearing that latch requires a
 * run of consecutive valid cycles. All state is held in the caller-owned
 * adm_health_state_t; no hidden global state is used.
 */
#include "adm.h"

/**
 * @brief Advance the 8-bit fault counter by one with saturation at 255.
 * @details For any input c in 0..254 counts the function returns c + 1. For
 *          c == ADM_FAULT_COUNT_MAX (255 counts) it returns 255 unchanged, so
 *          repeated fault cycles can never wrap the uint8_t counter back to 0.
 *          The function is pure and total over uint8_t, with no state.
 * @param fault_count Current unsigned 8-bit fault counter value, in counts.
 * @return Saturated next counter value: min(fault_count + 1, 255).
 * @satisfies SSY-LLR-006
 */
uint8_t adm_fault_count_step(uint8_t fault_count)
{
    if (fault_count >= ADM_FAULT_COUNT_MAX) {
        return ADM_FAULT_COUNT_MAX;
    }

    return (uint8_t)(fault_count + UINT8_C(1));
}

/**
 * @brief Clear the health counters without changing the latched fault state.
 * @details Resets both fault_count and recovery_count to 0 counts. It is used by
 *          adm_health_init() and is also available to a ground-maintenance or
 *          diagnostic reset. It intentionally does not clear fault_latched: only
 *          the recovery sequence or re-initialisation may clear a latched fault.
 *          A NULL state is ignored.
 * @param[in,out] state Health-monitor state whose counters are cleared; may be NULL.
 * @return None.
 * @satisfies SSY-LLR-099
 */
void adm_fault_count_clear(adm_health_state_t *state)
{
    if (state == NULL) {
        return;
    }

    state->fault_count = UINT8_C(0);
    state->recovery_count = UINT8_C(0);
}

/**
 * @brief Initialise a health-manager state to the healthy, unfaulted condition.
 * @details Clears the latched-fault flag and then clears both counters through
 *          adm_fault_count_clear().
 * @param[out] state Caller-owned health state to initialise; NULL is ignored.
 * @return None.
 */
void adm_health_init(adm_health_state_t *state)
{
    if (state == NULL) {
        return;
    }

    state->fault_latched = false;
    adm_fault_count_clear(state);
}

/**
 * @brief Update health state for one processing cycle and report whether it is healthy.
 * @details Behaviour by input and current state:
 *          - Invalid cycle (sample_valid == false): reset recovery_count to 0,
 *            advance fault_count through adm_fault_count_step() (saturating at
 *            255), and if the resulting fault_count is greater than or equal to
 *            ADM_HEALTH_FAULT_THRESHOLD (3 counts) set fault_latched to true.
 *            The latch, once set, is never cleared on an invalid cycle. Returns
 *            true only if no fault is latched after the update.
 *          - Valid cycle while a fault is latched: call adm_health_recover() to
 *            advance the consecutive-valid recovery sequence; the latch clears
 *            only when that function reports completion. Returns true only when
 *            the latch is clear after the update.
 *          - Valid cycle while no fault is latched: clear fault_count and
 *            recovery_count and return true. Thus fault_count counts consecutive
 *            invalid cycles before a latch, and a latched fault requires the
 *            recovery sequence in adm_health_recover().
 *          A NULL state returns false (treated as unhealthy) without any access.
 *          The return value is true exactly when the health state is unfaulted
 *          after this update.
 * @param[in,out] state Health state to update in place.
 * @param sample_valid true when this cycle's sample passed validation; false otherwise.
 * @return true when the resulting health state has no latched fault; false when
 *         the state is NULL or a fault is latched after the update.
 * @satisfies SSY-LLR-007
 */
bool adm_health_update(adm_health_state_t *state, bool sample_valid)
{
    if (state == NULL) {
        return false;
    }

    if (!sample_valid) {
        state->recovery_count = UINT8_C(0);
        state->fault_count = adm_fault_count_step(state->fault_count);

        if (state->fault_count >= ADM_HEALTH_FAULT_THRESHOLD) {
            state->fault_latched = true;
        }

        return !state->fault_latched;
    }

    if (state->fault_latched) {
        (void)adm_health_recover(state);
        return !state->fault_latched;
    }

    state->fault_count = UINT8_C(0);
    state->recovery_count = UINT8_C(0);
    return true;
}

/**
 * @brief Advance the consecutive-valid recovery sequence of a latched fault.
 * @details Recovery is deliberately slower than fault detection. Each call on a
 *          latched state represents one valid processing cycle: recovery_count is
 *          incremented by 1 count, up to ADM_HEALTH_RECOVERY_CYCLES (5 counts).
 *          On the call that reaches 5 consecutive valid counts, the function
 *          returns true and atomically clears fault_latched, fault_count and
 *          recovery_count. Before that count is reached it returns false and
 *          keeps the latch set. An invalid cycle is handled by adm_health_update(),
 *          which resets recovery_count to 0 so that the five valid cycles must be
 *          consecutive. If state is NULL or no fault is latched, the function
 *          returns false and changes nothing.
 * @param[in,out] state Health state whose recovery counter/latch may be updated.
 * @return true only when this call completed the 5th consecutive valid cycle and
 *         cleared the fault latch; false otherwise.
 * @satisfies SSY-LLR-012
 */
bool adm_health_recover(adm_health_state_t *state)
{
    if ((state == NULL) || !state->fault_latched) {
        return false;
    }

    if (state->recovery_count < ADM_HEALTH_RECOVERY_CYCLES) {
        state->recovery_count = (uint8_t)(state->recovery_count + UINT8_C(1));
    } else {
        /* Defensive only: normal operation clears the counter on recovery. */
    }

    if (state->recovery_count >= ADM_HEALTH_RECOVERY_CYCLES) {
        state->fault_latched = false;
        state->fault_count = UINT8_C(0);
        state->recovery_count = UINT8_C(0);
        return true;
    }

    return false;
}
