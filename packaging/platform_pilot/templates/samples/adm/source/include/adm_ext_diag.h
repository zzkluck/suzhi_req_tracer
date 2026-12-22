/**
 * @file adm_ext_diag.h
 * @brief Public interface of the optional synthetic extended diagnostic module.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * The header is listed in the adm_core target only when ADM_ENABLE_EXT_DIAG is
 * ON. It declares a small fixed-width-integer API and owns no storage.
 */
#ifndef ADM_EXT_DIAG_H
#define ADM_EXT_DIAG_H

#ifdef __cplusplus
extern "C" {
#endif

#include <stdint.h>
#include <stdbool.h>

/** Number of synthetic diagnostic channels representable in a uint32_t mask. */
#define ADM_EXT_DIAG_MAX_CHANNELS 4u

/** Ages strictly greater than this many milliseconds are reported as stale. */
#define ADM_EXT_DIAG_STALE_AGE_MS 250u

uint32_t adm_ext_diag_stale_channels(uint8_t enabled_mask,
                                     const uint32_t *sample_age_ms,
                                     uint32_t channel_count);

bool adm_ext_diag_is_degraded(uint32_t stale_mask, uint8_t enabled_mask);

#ifdef __cplusplus
}
#endif

#endif /* ADM_EXT_DIAG_H */
