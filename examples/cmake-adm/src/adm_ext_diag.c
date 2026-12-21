/**
 * @file adm_ext_diag.c
 * @brief Optional extended diagnostic channel-age screening for the synthetic ADM.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * This is an optional product translation unit compiled into adm_core only when
 * the CMake cache option ADM_ENABLE_EXT_DIAG is ON. It is an illustrative,
 * integer-only module created for the TraceWeave CMake import demonstration.
 * Its annotations are code-side clues only and are NOT approved requirements.
 */
#include "adm.h"
#include "adm_ext_diag.h"

#include <stddef.h>

/**
 * @brief Screen enabled extended diagnostic channels for stale sample ages.
 * @details Candidate intent (synthetic demo clue, not a formal requirement):
 *          the caller supplies a bit mask of enabled channels and an array of
 *          unsigned 32-bit sample ages in milliseconds. Only the low
 *          ADM_EXT_DIAG_MAX_CHANNELS bits of enabled_mask participate; bits
 *          beyond that mask, channels disabled by enabled_mask, and array
 *          entries at or beyond channel_count are ignored. A participating
 *          channel i is reported stale exactly when non-NULL sample_age_ms is
 *          supplied and sample_age_ms[i] is strictly greater than
 *          ADM_EXT_DIAG_STALE_AGE_MS (250 ms); the boundary value 250 ms is
 *          fresh. No memory is allocated or modified and the input mask is
 *          never altered. Returns a new bit mask whose set bits identify stale
 *          enabled channels; returns 0 when no channel is stale or when the
 *          inputs select no participating channels.
 * @param enabled_mask Bit mask of channels the caller has enabled.
 * @param sample_age_ms Caller-owned array of uint32_t ages in milliseconds.
 * @param channel_count Number of elements available in sample_age_ms.
 * @return Bit mask of enabled channels whose age exceeds the stale threshold.
 * @note A human reviewer must decide whether this clue should become a new
 *       low-level requirement. The tag SSY-LLR-013 is intentionally unknown to
 *       the bundled DOORS snapshot and must be surfaced for onboarding review,
 *       never silently treated as an approved requirement.
 * @satisfies SSY-LLR-013
 */
uint32_t adm_ext_diag_stale_channels(uint8_t enabled_mask,
                                     const uint32_t *sample_age_ms,
                                     uint32_t channel_count)
{
    const uint32_t participating =
        (uint32_t)enabled_mask & ((1u << ADM_EXT_DIAG_MAX_CHANNELS) - 1u);
    uint32_t stale_mask = 0u;
    uint32_t channel;

    if ((sample_age_ms == NULL) || (channel_count == 0u)) {
        return 0u;
    }

    for (channel = 0u; channel < ADM_EXT_DIAG_MAX_CHANNELS; ++channel) {
        const uint32_t bit = 1u << channel;

        if (((participating & bit) != 0u) && (channel < channel_count) &&
            (sample_age_ms[channel] > ADM_EXT_DIAG_STALE_AGE_MS)) {
            stale_mask |= bit;
        }
    }

    return stale_mask;
}

/**
 * @brief Report whether any enabled extended diagnostic channel is stale.
 * @details Helper predicate used by host-side callers of the synthetic demo.
 *          Bits outside enabled_mask and the four representable channel bits
 *          are ignored. This helper carries no separate requirement tag.
 * @param stale_mask Bit mask returned by adm_ext_diag_stale_channels.
 * @param enabled_mask Bit mask of channels the caller has enabled.
 * @return true when an enabled channel is present in stale_mask; false otherwise.
 */
bool adm_ext_diag_is_degraded(uint32_t stale_mask, uint8_t enabled_mask)
{
    const uint32_t participating =
        (uint32_t)enabled_mask & ((1u << ADM_EXT_DIAG_MAX_CHANNELS) - 1u);

    return (stale_mask & participating) != 0u;
}
