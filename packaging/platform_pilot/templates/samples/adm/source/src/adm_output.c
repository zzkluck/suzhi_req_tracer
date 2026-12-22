/**
 * @file adm_output.c
 * @brief Fail-safe output conditioning for the synthetic ADM.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * On power-up, an invalid or stale input, or a latched health fault, the monitor
 * publishes the fixed fail-safe output defined here rather than extrapolating a
 * comforting value. The function performs only fixed assignments to the caller's
 * output record.
 */
#include "adm.h"

/**
 * @brief Force the published ADM output to its fixed fail-safe default.
 * @details Assigns the following values to *output:
 *          - valid = false (the published data are not to be consumed as valid);
 *          - altitude_ft = 0 ft;
 *          - vertical_speed_fpm = 0 ft/min;
 *          - alert_level = ADM_ALERT_WARNING.
 *          This is the same default established at power-up/monitor
 *          initialisation by adm_monitor_init(). While the monitor remains
 *          fail-safe, callers must not replace these values with stale,
 *          extrapolated or unvalidated data. Calling the function repeatedly is
 *          harmless and always produces the identical output. A NULL output
 *          pointer is ignored without any memory access.
 * @param[out] output Output record to put in the fail-safe state; may be NULL.
 * @return None.
 * @satisfies SSY-LLR-010
 */
void adm_output_set_safe(adm_output_t *output)
{
    if (output == NULL) {
        return;
    }

    output->valid = false;
    output->altitude_ft = INT32_C(0);
    output->vertical_speed_fpm = INT32_C(0);
    output->alert_level = ADM_ALERT_WARNING;
}
