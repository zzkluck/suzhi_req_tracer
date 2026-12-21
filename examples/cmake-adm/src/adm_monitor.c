/**
 * @file adm_monitor.c
 * @brief Top-level one-cycle orchestration of the synthetic ADM monitor.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * This module wires the small, independently testable building blocks together:
 * input freshness and range checks, pressure-altitude tracking with vertical
 * speed limiting, latched health supervision, altitude alert hysteresis and
 * fail-safe output publication. It is demonstration control flow, not a
 * partitioned or certified executive.
 */
#include "adm.h"

/**
 * @brief Initialise a complete ADM monitor context to the power-up safe state.
 * @details Zero-initialises the whole context, then initialises the health
 *          manager (counters clear, no latched fault) and publishes the fixed
 *          fail-safe output through adm_output_set_safe(). Because the output is
 *          fail-safe and valid is false, the monitor may be observed safely
 *          before its first processing call. A NULL monitor pointer is ignored.
 * @param[out] monitor Caller-owned monitor context to initialise; may be NULL.
 * @return None.
 */
void adm_monitor_init(adm_monitor_t *monitor)
{
    if (monitor == NULL) {
        return;
    }

    *monitor = (adm_monitor_t){0};
    adm_health_init(&monitor->health);
    adm_output_set_safe(&monitor->output);
}

/**
 * @brief Run one processing cycle of the synthetic ADM monitor.
 * @details Cycle semantics:
 *          1. Increment cycle_count (wrapping). A cycle is accepted only if
 *             sample is non-NULL, its capture timestamp is fresh for now_ms
 *             according to adm_timestamp_is_fresh(), and adm_altitude_step()
 *             accepts its raw pressure code. Timestamp freshness uses a wrapping
 *             32-bit millisecond counter. The altitude tracker is updated only
 *             for accepted samples.
 *          2. An unaccepted cycle increments rejected_cycles, feeds false to
 *             adm_health_update(), and immediately publishes the fail-safe output
 *             via adm_output_set_safe(). If a health fault is latched after that
 *             update, fault_cycles is incremented and the alert latch is cleared.
 *             The function returns false.
 *          3. For an accepted sample, adm_health_update() is called with true.
 *             While a fault remains latched (including the five-cycle recovery
 *             run) the published output stays fail-safe, fault_cycles increments
 *             and false is returned; the internal altitude tracker still tracks
 *             accepted samples so it can resume smoothly after recovery.
 *          4. Once health is unfaulted, adm_alert_update() evaluates the latched
 *             altitude alert for the accepted altitude and the monitor publishes
 *             valid = true with the limited altitude, its rounded vertical speed
 *             and the mapped alert level. The function returns true.
 *          All state lives in *monitor; no global or dynamically allocated state
 *          is used.
 * @param[in,out] monitor Previously initialised monitor context; NULL returns false.
 * @param now_ms Current processing time on the wrapping millisecond counter.
 * @param sample Pressure sample to evaluate; NULL marks a missing/invalid cycle.
 * @return true when this cycle published a valid, unfaulted output; false when
 *         the sample was rejected, health was latched, or monitor was NULL.
 */
bool adm_monitor_step(adm_monitor_t *monitor, uint32_t now_ms,
                      const adm_pressure_sample_t *sample)
{
    if (monitor == NULL) {
        return false;
    }

    monitor->cycle_count = monitor->cycle_count + UINT32_C(1);

    adm_altitude_output_t candidate = {INT32_C(0), INT32_C(0), false};
    bool sample_accepted = false;

    if ((sample != NULL) && adm_timestamp_is_fresh(now_ms, sample->timestamp_ms)) {
        sample_accepted = adm_altitude_step(&monitor->altitude, sample->timestamp_ms,
                                            sample->raw_counts, &candidate);
    } else {
        /* Missing or stale sample: handled as an unaccepted cycle below. */
    }

    if (!sample_accepted) {
        monitor->rejected_cycles = monitor->rejected_cycles + UINT32_C(1);
        (void)adm_health_update(&monitor->health, false);

        if (monitor->health.fault_latched) {
            monitor->fault_cycles = monitor->fault_cycles + UINT32_C(1);
            monitor->alert.exceedance_latched = false;
        } else {
            /* Below the latch threshold: output is still fail-safe this cycle. */
        }

        adm_output_set_safe(&monitor->output);
        return false;
    }

    const bool healthy = adm_health_update(&monitor->health, true);

    if (!healthy) {
        monitor->fault_cycles = monitor->fault_cycles + UINT32_C(1);
        monitor->alert.exceedance_latched = false;
        adm_output_set_safe(&monitor->output);
        return false;
    }

    const adm_alert_level_t alert_level = adm_alert_update(&monitor->alert, candidate.altitude_ft);

    monitor->output.valid = true;
    monitor->output.altitude_ft = candidate.altitude_ft;
    monitor->output.vertical_speed_fpm = candidate.vertical_speed_fpm;
    monitor->output.alert_level = alert_level;
    return true;
}

/**
 * @brief Return a read-only pointer to the most recently published monitor output.
 * @details The returned pointer aliases monitor->output inside the caller-owned
 *          context and remains valid only while that context is valid and not
 *          modified. A NULL monitor yields a NULL pointer.
 * @param monitor Monitor context to read; may be NULL.
 * @return Address of the published output record, or NULL when monitor is NULL.
 */
const adm_output_t *adm_monitor_output(const adm_monitor_t *monitor)
{
    if (monitor == NULL) {
        return NULL;
    }

    return &monitor->output;
}
