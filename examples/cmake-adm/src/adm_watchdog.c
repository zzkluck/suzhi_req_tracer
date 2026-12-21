/**
 * @file adm_watchdog.c
 * @brief Synthetic watchdog service-window model for the ADM demonstration.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * Models a windowed watchdog service check with a startup grace window and a
 * bounded interval between subsequent services. The model is a plain integer
 * state machine; it does not touch hardware registers or reset the processor.
 */
#include "adm.h"

/**
 * @brief Initialise a synthetic watchdog service state.
 * @details Records the monitor start time, clears the serviced flag and clears
 *          any previous sticky fault so that the next service is treated as the
 *          first service after power-up. A NULL pointer is ignored.
 * @param[out] watchdog Watchdog state to initialise; may be NULL.
 * @param start_ms Monitor start time on the wrapping millisecond counter.
 * @return None.
 */
void adm_watchdog_init(adm_watchdog_state_t *watchdog, uint32_t start_ms)
{
    if (watchdog == NULL) {
        return;
    }

    watchdog->window_start_ms = start_ms;
    watchdog->last_service_ms = start_ms;
    watchdog->serviced = false;
    watchdog->fault = false;
}

/**
 * @brief Present one watchdog service (pet) at a given time and judge its timing.
 * @details First service after adm_watchdog_init(): accepted when the unsigned
 *          32-bit elapsed time since window_start_ms is at most
 *          ADM_WATCHDOG_WINDOW_MS (100 ms), i.e. the startup service window is
 *          the closed interval [0, 100] ms after start. Any first service later
 *          than 100 ms is a timeout and fails.
 *          Subsequent services: let interval = now_ms - last_service_ms as an
 *          unsigned 32-bit millisecond difference. The service is accepted only
 *          when 40 ms <= interval <= 100 ms (ADM_WATCHDOG_MIN_INTERVAL_MS through
 *          ADM_WATCHDOG_MAX_INTERVAL_MS inclusive). An interval below 40 ms is an
 *          early service; an interval above 100 ms is a timeout. Both reject the
 *          service, leave last_service_ms unchanged and set the sticky fault flag.
 *          Once fault is set, every later service returns false until the state
 *          is re-initialised with adm_watchdog_init(). An accepted service updates
 *          last_service_ms to now_ms and returns true. A NULL state returns false.
 * @param[in,out] watchdog Watchdog state to update in place.
 * @param now_ms Current time on the same wrapping millisecond counter as init.
 * @return true when the service is accepted; false when it is early, late,
 *         already faulted, or the state pointer is NULL.
 */
bool adm_watchdog_service(adm_watchdog_state_t *watchdog, uint32_t now_ms)
{
    if (watchdog == NULL) {
        return false;
    }

    if (watchdog->fault) {
        return false;
    }

    if (!watchdog->serviced) {
        const uint32_t startup_delay_ms = now_ms - watchdog->window_start_ms;

        if (startup_delay_ms <= ADM_WATCHDOG_WINDOW_MS) {
            watchdog->last_service_ms = now_ms;
            watchdog->serviced = true;
            return true;
        }

        watchdog->fault = true;
        return false;
    }

    const uint32_t interval_ms = now_ms - watchdog->last_service_ms;

    if ((interval_ms >= ADM_WATCHDOG_MIN_INTERVAL_MS) &&
        (interval_ms <= ADM_WATCHDOG_MAX_INTERVAL_MS)) {
        watchdog->last_service_ms = now_ms;
        return true;
    }

    watchdog->fault = true;
    return false;
}
