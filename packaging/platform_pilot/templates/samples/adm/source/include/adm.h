/**
 * @file adm.h
 * @brief Public types, constants and API for the synthetic ADM air data monitor.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * This is a self-contained demonstration engineering artifact written for the
 * SSY TraceWeave prototype. It is not derived from a real aircraft programme,
 * has not been reviewed or approved by any certification authority, and must
 * not be used as airworthiness evidence or as a basis for operational flight
 * software.
 *
 * Requirement trace annotations, when present, live on function definitions in
 * the C sources rather than on these prototypes, so each linked code location
 * is declared exactly once.
 */
#ifndef ADM_H
#define ADM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ------------------------------------------------------------------------- */
/* Synthetic LLR parameters                                                   */
/* ------------------------------------------------------------------------- */

/** @brief Maximum accepted sample age for SSY-LLR-001, in milliseconds. */
#define ADM_SAMPLE_MAX_AGE_MS UINT32_C(100)

/** @brief Inclusive lower bound for a plausible raw pressure ADC code. */
#define ADM_PRESSURE_RAW_MIN_COUNTS INT32_C(400)

/** @brief Inclusive upper bound for a plausible raw pressure ADC code. */
#define ADM_PRESSURE_RAW_MAX_COUNTS INT32_C(3800)

/** @brief Nominal 12-bit ADC full-scale code used by the demo transfer curve. */
#define ADM_ADC_FULL_SCALE_COUNTS INT32_C(4095)

/** @brief Nominal ADC full-scale pressure in pascals used by the demo. */
#define ADM_ADC_FULL_SCALE_PRESSURE_PA UINT32_C(120000)

/** @brief Lowest pressure-altitude anchor of the ISA lookup table, in feet. */
#define ADM_ISA_TABLE_MIN_ALT_FT INT32_C(-1000)

/** @brief Highest pressure-altitude anchor of the ISA lookup table, in feet. */
#define ADM_ISA_TABLE_MAX_ALT_FT INT32_C(50000)

/** @brief Spacing between adjacent ISA lookup anchors, in feet. */
#define ADM_ISA_TABLE_STEP_FT INT32_C(1000)

/** @brief Number of pressure anchors in the ISA lookup table. */
#define ADM_ISA_TABLE_POINTS 52u

/** @brief Maximum magnitude of the limited vertical speed, in ft/min. */
#define ADM_MAX_VERTICAL_SPEED_FPM INT32_C(6000)

/** @brief Pressure altitude at and above which CAUTION is mapped. */
#define ADM_ALTITUDE_CAUTION_FT INT32_C(12000)

/** @brief Pressure altitude at and above which WARNING is mapped. */
#define ADM_ALTITUDE_WARNING_FT INT32_C(15000)

/** @brief Upper trigger threshold of the synthetic altitude-exceedance latch. */
#define ADM_ALTITUDE_TRIGGER_FT INT32_C(12000)

/** @brief Lower release threshold of the synthetic altitude-exceedance latch. */
#define ADM_ALTITUDE_RELEASE_FT INT32_C(11800)

/** @brief Number of consecutive invalid samples that latches a health fault. */
#define ADM_HEALTH_FAULT_THRESHOLD UINT8_C(3)

/** @brief Number of consecutive valid samples required to clear a latched fault. */
#define ADM_HEALTH_RECOVERY_CYCLES UINT8_C(5)

/** @brief Maximum representable value of the 8-bit saturating fault counter. */
#define ADM_FAULT_COUNT_MAX UINT8_C(255)

/** @brief Length of one synthetic watchdog service window, in milliseconds. */
#define ADM_WATCHDOG_WINDOW_MS UINT32_C(100)

/** @brief Minimum accepted interval between two watchdog services, in milliseconds. */
#define ADM_WATCHDOG_MIN_INTERVAL_MS UINT32_C(40)

/** @brief Maximum accepted watchdog service interval, in milliseconds. */
#define ADM_WATCHDOG_MAX_INTERVAL_MS UINT32_C(100)

/* ------------------------------------------------------------------------- */
/* Types                                                                      */
/* ------------------------------------------------------------------------- */

/**
 * @brief Advisory level published by the alerting function.
 */
typedef enum {
    ADM_ALERT_NONE = 0,    /**< Within the normal advisory band. */
    ADM_ALERT_CAUTION = 1, /**< Above the caution threshold, below warning. */
    ADM_ALERT_WARNING = 2  /**< At or above the warning threshold. */
} adm_alert_level_t;

/**
 * @brief One raw pressure sample together with its capture timestamp.
 */
typedef struct {
    uint32_t timestamp_ms; /**< Sample capture time on the wrapping millisecond counter. */
    int32_t raw_counts;    /**< Raw, unvalidated pressure ADC code in counts. */
} adm_pressure_sample_t;

/**
 * @brief Output produced by one pressure-altitude processing step.
 */
typedef struct {
    int32_t altitude_ft;        /**< Limited pressure altitude, in feet. */
    int32_t vertical_speed_fpm; /**< Rounded vertical speed represented by this step, in ft/min. */
    bool rate_limited;          /**< True when the target altitude was not reached because of rate limiting. */
} adm_altitude_output_t;

/**
 * @brief Persistent state of the vertical-speed limiting function.
 */
typedef struct {
    bool initialized;         /**< False until the first accepted pressure sample. */
    uint32_t last_timestamp_ms; /**< Timestamp of the last accepted sample. */
    int32_t altitude_ft;      /**< Last published (limited) pressure altitude, in feet. */
} adm_altitude_state_t;

/**
 * @brief Persistent state of the altitude-exceedance alert hysteresis.
 */
typedef struct {
    bool exceedance_latched; /**< True while the high-altitude alert remains latched. */
} adm_alert_state_t;

/**
 * @brief Persistent state of the fault health management function.
 */
typedef struct {
    uint8_t fault_count;     /**< Consecutive-invalid counter, saturating at 255. */
    uint8_t recovery_count;  /**< Consecutive-valid counter accumulated while fault-latched. */
    bool fault_latched;      /**< True while the health monitor is in the latched fault state. */
} adm_health_state_t;

/**
 * @brief Published monitor output. The safe state is produced by adm_output_set_safe().
 */
typedef struct {
    bool valid;                    /**< True only when this cycle published a fresh, in-range output. */
    int32_t altitude_ft;           /**< Published pressure altitude in feet. */
    int32_t vertical_speed_fpm;    /**< Published vertical speed in ft/min. */
    adm_alert_level_t alert_level; /**< Published advisory level. */
} adm_output_t;

/**
 * @brief Persistent state of the synthetic watchdog service-window model.
 */
typedef struct {
    uint32_t window_start_ms; /**< Monitor start time on the wrapping millisecond counter. */
    uint32_t last_service_ms; /**< Time of the most recent accepted service. */
    bool serviced;            /**< False until the first accepted service after init. */
    bool fault;               /**< Sticky failure flag set by an early or late service. */
} adm_watchdog_state_t;

/**
 * @brief Complete top-level ADM monitor context used by adm_monitor_step().
 */
typedef struct {
    adm_altitude_state_t altitude; /**< Altitude tracker and rate limiter state. */
    adm_alert_state_t alert;       /**< Alert hysteresis state. */
    adm_health_state_t health;     /**< Fault/recovery health state. */
    adm_output_t output;           /**< Last published output, always valid or fail-safe. */
    uint32_t cycle_count;          /**< Number of step calls since init (wrapping). */
    uint32_t rejected_cycles;      /**< Step calls that did not yield an accepted sample (wrapping). */
    uint32_t fault_cycles;         /**< Accepted/rejected cycles spent with a latched fault (wrapping). */
} adm_monitor_t;

/* ------------------------------------------------------------------------- */
/* adm_input.c                                                                */
/* ------------------------------------------------------------------------- */

bool adm_timestamp_is_fresh(uint32_t now_ms, uint32_t sample_ms);
bool adm_pressure_raw_in_range(int32_t raw_counts);
uint32_t adm_raw_counts_to_pressure_pa(int32_t raw_counts);

/* ------------------------------------------------------------------------- */
/* adm_altitude.c                                                             */
/* ------------------------------------------------------------------------- */

int32_t adm_pressure_to_altitude_ft(uint32_t pressure_pa);
int32_t adm_altitude_rate_limit(int32_t requested_fpm);
bool adm_altitude_step(adm_altitude_state_t *state, uint32_t timestamp_ms,
                       int32_t pressure_counts, adm_altitude_output_t *output);

/* ------------------------------------------------------------------------- */
/* adm_alert.c                                                                */
/* ------------------------------------------------------------------------- */

adm_alert_level_t adm_alert_level(int32_t altitude_ft);
bool adm_alert_hysteresis_trigger(int32_t altitude_ft);
bool adm_alert_hysteresis_release(int32_t altitude_ft);
adm_alert_level_t adm_alert_update(adm_alert_state_t *state, int32_t altitude_ft);

/* ------------------------------------------------------------------------- */
/* adm_health.c                                                               */
/* ------------------------------------------------------------------------- */

uint8_t adm_fault_count_step(uint8_t fault_count);
void adm_fault_count_clear(adm_health_state_t *state);
bool adm_health_update(adm_health_state_t *state, bool sample_valid);
bool adm_health_recover(adm_health_state_t *state);
void adm_health_init(adm_health_state_t *state);

/* ------------------------------------------------------------------------- */
/* adm_output.c                                                               */
/* ------------------------------------------------------------------------- */

void adm_output_set_safe(adm_output_t *output);

/* ------------------------------------------------------------------------- */
/* adm_watchdog.c                                                             */
/* ------------------------------------------------------------------------- */

void adm_watchdog_init(adm_watchdog_state_t *watchdog, uint32_t start_ms);
bool adm_watchdog_service(adm_watchdog_state_t *watchdog, uint32_t now_ms);

/* ------------------------------------------------------------------------- */
/* adm_config.c                                                               */
/* ------------------------------------------------------------------------- */

uint16_t adm_crc16_ccitt_false(const uint8_t *data, size_t length);
bool adm_config_crc_valid(const uint8_t *config_image, size_t length);

/* ------------------------------------------------------------------------- */
/* adm_monitor.c                                                              */
/* ------------------------------------------------------------------------- */

void adm_monitor_init(adm_monitor_t *monitor);
bool adm_monitor_step(adm_monitor_t *monitor, uint32_t now_ms,
                      const adm_pressure_sample_t *sample);
const adm_output_t *adm_monitor_output(const adm_monitor_t *monitor);

#ifdef __cplusplus
}
#endif

#endif /* ADM_H */
