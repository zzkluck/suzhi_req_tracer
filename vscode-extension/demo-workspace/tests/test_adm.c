/*
 * SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * test_adm.c — dependency-free C11 host self-test for the synthetic ADM demo.
 * Exercises every public production function through normal, boundary and error
 * cases. It is a developer smoke/unit test, not an independent verification
 * activity and not certification evidence.
 */
#include "adm.h"

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned g_checks = 0u;
static unsigned g_failures = 0u;

#define CHECK(condition)                                                       \
    do {                                                                       \
        ++g_checks;                                                            \
        if (!(condition)) {                                                    \
            ++g_failures;                                                      \
            fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__,            \
                    #condition);                                               \
        }                                                                      \
    } while (0)

#define CHECK_EQ(actual, expected)                                             \
    do {                                                                       \
        const long long actual_value_ = (long long)(actual);                   \
        const long long expected_value_ = (long long)(expected);               \
        ++g_checks;                                                            \
        if (actual_value_ != expected_value_) {                                \
            ++g_failures;                                                      \
            fprintf(stderr,                                                    \
                    "FAIL %s:%d: %s = %lld, expected %s = %lld\n",            \
                    __FILE__, __LINE__, #actual, actual_value_, #expected,     \
                    expected_value_);                                          \
        }                                                                      \
    } while (0)

static int32_t target_for_raw_counts(int32_t raw_counts)
{
    return adm_pressure_to_altitude_ft(adm_raw_counts_to_pressure_pa(raw_counts));
}

static void test_timestamp_freshness(void)
{
    CHECK(adm_timestamp_is_fresh(UINT32_C(1000), UINT32_C(1000)));
    CHECK(adm_timestamp_is_fresh(UINT32_C(1100), UINT32_C(1000)));
    CHECK(!adm_timestamp_is_fresh(UINT32_C(1101), UINT32_C(1000)));
    CHECK(adm_timestamp_is_fresh(UINT32_C(1036), UINT32_C(1000)));
    CHECK(adm_timestamp_is_fresh(UINT32_C(1037), UINT32_C(1000)));

    /* Unsigned subtraction across a monotonic counter wrap. */
    CHECK(adm_timestamp_is_fresh(UINT32_C(0x00000020), UINT32_C(0xFFFFFFF0)));
    CHECK(adm_timestamp_is_fresh(UINT32_C(0x00000054), UINT32_C(0xFFFFFFF0)));
    CHECK(!adm_timestamp_is_fresh(UINT32_C(0x00000055), UINT32_C(0xFFFFFFF0)));
    CHECK(adm_timestamp_is_fresh(UINT32_C(0x00000000), UINT32_C(0xFFFFFFF0)));

    /* A timestamp ahead of "now" wraps to a huge unsigned age and is stale. */
    CHECK(!adm_timestamp_is_fresh(UINT32_C(1000), UINT32_C(1050)));
    CHECK(!adm_timestamp_is_fresh(UINT32_C(0), UINT32_C(1)));
    CHECK(adm_timestamp_is_fresh(UINT32_C(0), UINT32_C(0)));
}

static void test_pressure_raw_range(void)
{
    CHECK(adm_pressure_raw_in_range(INT32_C(400)));
    CHECK(adm_pressure_raw_in_range(INT32_C(401)));
    CHECK(adm_pressure_raw_in_range(INT32_C(2047)));
    CHECK(adm_pressure_raw_in_range(INT32_C(3799)));
    CHECK(adm_pressure_raw_in_range(INT32_C(3800)));

    CHECK(!adm_pressure_raw_in_range(INT32_C(399)));
    CHECK(!adm_pressure_raw_in_range(INT32_C(0)));
    CHECK(!adm_pressure_raw_in_range(INT32_C(-1)));
    CHECK(!adm_pressure_raw_in_range(INT32_MIN));
    CHECK(!adm_pressure_raw_in_range(INT32_C(3801)));
    CHECK(!adm_pressure_raw_in_range(INT32_MAX));
}

static void test_raw_counts_to_pressure_transfer(void)
{
    CHECK_EQ(adm_raw_counts_to_pressure_pa(INT32_C(0)), 0);
    CHECK_EQ(adm_raw_counts_to_pressure_pa(INT32_C(400)), 11722);
    CHECK_EQ(adm_raw_counts_to_pressure_pa(INT32_C(2047)), 59985);
    CHECK_EQ(adm_raw_counts_to_pressure_pa(INT32_C(2048)), 60015);
    CHECK_EQ(adm_raw_counts_to_pressure_pa(INT32_C(3800)), 111355);
    CHECK_EQ(adm_raw_counts_to_pressure_pa(INT32_C(4095)), 120000);
    CHECK_EQ(adm_raw_counts_to_pressure_pa(INT32_C(-100)), 0);
    CHECK_EQ(adm_raw_counts_to_pressure_pa(INT32_MAX), 120000);
}

static void test_pressure_altitude(void)
{
    static const struct {
        uint32_t pressure_pa;
        int32_t altitude_ft;
    } anchors[] = {
        {UINT32_C(105041), INT32_C(-1000)},
        {UINT32_C(101325), INT32_C(0)},
        {UINT32_C(97717), INT32_C(1000)},
        {UINT32_C(72428), INT32_C(9000)},
        {UINT32_C(52722), INT32_C(17000)},
        {UINT32_C(50600), INT32_C(18000)},
        {UINT32_C(23842), INT32_C(35000)},
        {UINT32_C(22729), INT32_C(36000)},
        {UINT32_C(11597), INT32_C(50000)}
    };

    for (size_t i = 0u; i < (sizeof anchors / sizeof anchors[0]); ++i) {
        CHECK_EQ(adm_pressure_to_altitude_ft(anchors[i].pressure_pa), anchors[i].altitude_ft);
    }

    /* Saturation at both ends of the pressure domain, including uint32 extremes. */
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(105042)), -1000);
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(200000)), -1000);
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_MAX), -1000);
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(11596)), 50000);
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(1)), 50000);
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(0)), 50000);

    /* Linear interpolation and nearest-foot rounding. */
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(105040)), -1000);
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(105039)), -999);
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(105038)), -999);
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(103183)), -500);
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(95965)), 1500);
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(120000)), -1000);

    /* As pressure rises over the whole domain, altitude is non-increasing. */
    int32_t previous_altitude = adm_pressure_to_altitude_ft(UINT32_C(11597));
    CHECK_EQ(previous_altitude, 50000);
    for (uint32_t pressure = UINT32_C(11598); pressure <= UINT32_C(105041); pressure += UINT32_C(17)) {
        const int32_t altitude = adm_pressure_to_altitude_ft(pressure);
        CHECK(altitude <= previous_altitude);
        CHECK((altitude >= -1000) && (altitude <= 50000));
        previous_altitude = altitude;
    }
    CHECK_EQ(adm_pressure_to_altitude_ft(UINT32_C(105041)), -1000);

    /* The raw transfer plus ISA table covers the accepted raw counts domain. */
    CHECK_EQ(target_for_raw_counts(INT32_C(400)), adm_pressure_to_altitude_ft(UINT32_C(11722)));
    CHECK((target_for_raw_counts(INT32_C(400)) > 49000) && (target_for_raw_counts(INT32_C(400)) <= 50000));
    CHECK_EQ(target_for_raw_counts(INT32_C(3800)), -1000);
}

static void test_altitude_rate_limit(void)
{
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(0)), 0);
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(1)), 1);
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(5999)), 5999);
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(6000)), 6000);
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(6001)), 6000);
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(20000)), 6000);
    CHECK_EQ(adm_altitude_rate_limit(INT32_MAX), 6000);
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(-1)), -1);
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(-5999)), -5999);
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(-6000)), -6000);
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(-6001)), -6000);
    CHECK_EQ(adm_altitude_rate_limit(INT32_C(-20000)), -6000);
    CHECK_EQ(adm_altitude_rate_limit(INT32_MIN), -6000);
}

static void test_altitude_step(void)
{
    adm_altitude_state_t state = {false, UINT32_C(0), INT32_C(0)};
    adm_altitude_output_t output = {INT32_C(777), INT32_C(888), true};

    CHECK(!adm_altitude_step(NULL, UINT32_C(0), INT32_C(2047), &output));
    CHECK(!adm_altitude_step(&state, UINT32_C(0), INT32_C(2047), NULL));

    /* Out-of-range raw code is rejected without touching state or output. */
    CHECK(!adm_altitude_step(&state, UINT32_C(1000), INT32_C(399), &output));
    CHECK(!adm_altitude_step(&state, UINT32_C(1000), INT32_C(3801), &output));
    CHECK(!state.initialized);
    CHECK_EQ(output.altitude_ft, 777);
    CHECK_EQ(output.vertical_speed_fpm, 888);
    CHECK(output.rate_limited);

    /* First accepted sample loads the target directly with zero vertical speed. */
    const int32_t sea_level_area_target = target_for_raw_counts(INT32_C(2047));
    CHECK(adm_altitude_step(&state, UINT32_C(1000), INT32_C(2047), &output));
    CHECK(state.initialized);
    CHECK_EQ(state.last_timestamp_ms, 1000);
    CHECK_EQ(state.altitude_ft, sea_level_area_target);
    CHECK_EQ(output.altitude_ft, sea_level_area_target);
    CHECK_EQ(output.vertical_speed_fpm, 0);
    CHECK(!output.rate_limited);

    /* Large upward demand over 100 ms is limited to floor(6000*100/60000)=10 ft. */
    const int32_t before_up = state.altitude_ft;
    CHECK(adm_altitude_step(&state, UINT32_C(1100), INT32_C(1000), &output));
    CHECK_EQ(output.altitude_ft, before_up + 10);
    CHECK_EQ(state.altitude_ft, before_up + 10);
    CHECK_EQ(state.last_timestamp_ms, 1100);
    CHECK_EQ(output.vertical_speed_fpm, 6000);
    CHECK(output.rate_limited);

    /* Large downward demand over 100 ms is limited to -10 ft. */
    adm_altitude_state_t down_state = {true, UINT32_C(1000), INT32_C(20000)};
    CHECK(adm_altitude_step(&down_state, UINT32_C(1100), INT32_C(3800), &output));
    CHECK_EQ(output.altitude_ft, 19990);
    CHECK_EQ(output.vertical_speed_fpm, -6000);
    CHECK(output.rate_limited);
    CHECK(down_state.altitude_ft == 19990);
    CHECK_EQ(down_state.last_timestamp_ms, 1100);

    /* Small demand inside the limit reaches the target exactly, without flag. */
    const int32_t raw2048_target = target_for_raw_counts(INT32_C(2048));
    adm_altitude_state_t small_state = {true, UINT32_C(1000), raw2048_target - INT32_C(4)};
    CHECK(adm_altitude_step(&small_state, UINT32_C(2000), INT32_C(2048), &output));
    CHECK_EQ(output.altitude_ft, raw2048_target);
    CHECK_EQ(output.vertical_speed_fpm, 240);
    CHECK(!output.rate_limited);
    CHECK_EQ(small_state.altitude_ft, raw2048_target);

    /* Exactly at the allowed boundary: +6000 ft/min over 100 ms = +10 ft. */
    adm_altitude_state_t boundary_state = {true, UINT32_C(1000), raw2048_target - INT32_C(10)};
    CHECK(adm_altitude_step(&boundary_state, UINT32_C(1100), INT32_C(2048), &output));
    CHECK_EQ(output.altitude_ft, raw2048_target);
    CHECK_EQ(output.vertical_speed_fpm, 6000);
    CHECK(!output.rate_limited);

    /* dt_ms == 0 holds altitude and reports zero speed but flags the shortfall. */
    adm_altitude_state_t zero_dt_state = {true, UINT32_C(5000), raw2048_target - INT32_C(3)};
    CHECK(adm_altitude_step(&zero_dt_state, UINT32_C(5000), INT32_C(2048), &output));
    CHECK_EQ(output.altitude_ft, raw2048_target - 3);
    CHECK_EQ(output.vertical_speed_fpm, 0);
    CHECK(output.rate_limited);
    CHECK_EQ(zero_dt_state.last_timestamp_ms, 5000);

    /* Unsigned timestamp subtraction across wrap: dt = 16 ms -> allowed 1 ft. */
    adm_altitude_state_t wrap_state = {true, UINT32_C(0xFFFFFFF0), raw2048_target + INT32_C(100)};
    CHECK(adm_altitude_step(&wrap_state, UINT32_C(0x00000000), INT32_C(2048), &output));
    CHECK_EQ(output.altitude_ft, raw2048_target + 99);
    CHECK_EQ(output.vertical_speed_fpm, -3750);
    CHECK(output.rate_limited);
    CHECK_EQ(wrap_state.last_timestamp_ms, 0);

    /* A very long gap cannot overflow the multiplication. */
    adm_altitude_state_t long_gap_state = {true, UINT32_C(0), INT32_C(0)};
    CHECK(adm_altitude_step(&long_gap_state, UINT32_MAX, INT32_C(2047), &output));
    CHECK_EQ(output.altitude_ft, sea_level_area_target);
    CHECK(!output.rate_limited);
    CHECK((output.vertical_speed_fpm >= -6000) && (output.vertical_speed_fpm <= 6000));
}

static void test_alert_level(void)
{
    CHECK_EQ(ADM_ALERT_NONE, 0);
    CHECK_EQ(ADM_ALERT_CAUTION, 1);
    CHECK_EQ(ADM_ALERT_WARNING, 2);

    CHECK_EQ(adm_alert_level(INT32_MIN), ADM_ALERT_NONE);
    CHECK_EQ(adm_alert_level(INT32_C(-500)), ADM_ALERT_NONE);
    CHECK_EQ(adm_alert_level(INT32_C(0)), ADM_ALERT_NONE);
    CHECK_EQ(adm_alert_level(INT32_C(11999)), ADM_ALERT_NONE);
    CHECK_EQ(adm_alert_level(INT32_C(12000)), ADM_ALERT_CAUTION);
    CHECK_EQ(adm_alert_level(INT32_C(12001)), ADM_ALERT_CAUTION);
    CHECK_EQ(adm_alert_level(INT32_C(14999)), ADM_ALERT_CAUTION);
    CHECK_EQ(adm_alert_level(INT32_C(15000)), ADM_ALERT_WARNING);
    CHECK_EQ(adm_alert_level(INT32_C(15001)), ADM_ALERT_WARNING);
    CHECK_EQ(adm_alert_level(INT32_MAX), ADM_ALERT_WARNING);
}

static void test_alert_hysteresis(void)
{
    CHECK(adm_alert_hysteresis_trigger(INT32_C(12000)));
    CHECK(adm_alert_hysteresis_trigger(INT32_C(12001)));
    CHECK(adm_alert_hysteresis_trigger(INT32_MAX));
    CHECK(!adm_alert_hysteresis_trigger(INT32_C(11999)));
    CHECK(!adm_alert_hysteresis_trigger(INT32_MIN));

    CHECK(adm_alert_hysteresis_release(INT32_C(11800)));
    CHECK(adm_alert_hysteresis_release(INT32_C(11799)));
    CHECK(adm_alert_hysteresis_release(INT32_MIN));
    CHECK(!adm_alert_hysteresis_release(INT32_C(11801)));
    CHECK(!adm_alert_hysteresis_release(INT32_MAX));

    adm_alert_state_t state = {false};

    /* Below trigger: clear and NONE even inside the band. */
    CHECK_EQ(adm_alert_update(&state, INT32_C(11999)), ADM_ALERT_NONE);
    CHECK(!state.exceedance_latched);
    CHECK_EQ(adm_alert_update(&state, INT32_C(11500)), ADM_ALERT_NONE);
    CHECK(!state.exceedance_latched);

    /* Reaching the trigger sets the latch and returns CAUTION. */
    CHECK_EQ(adm_alert_update(&state, INT32_C(12000)), ADM_ALERT_CAUTION);
    CHECK(state.exceedance_latched);

    /* Inside the release band a latched alert cannot fall back to NONE. */
    CHECK_EQ(adm_alert_update(&state, INT32_C(11999)), ADM_ALERT_CAUTION);
    CHECK(state.exceedance_latched);
    CHECK_EQ(adm_alert_update(&state, INT32_C(11801)), ADM_ALERT_CAUTION);
    CHECK(state.exceedance_latched);

    /* At the release threshold exactly, the latch clears and output is NONE. */
    CHECK_EQ(adm_alert_update(&state, INT32_C(11800)), ADM_ALERT_NONE);
    CHECK(!state.exceedance_latched);
    CHECK_EQ(adm_alert_update(&state, INT32_C(11999)), ADM_ALERT_NONE);
    CHECK(!state.exceedance_latched);

    /* Latch at the warning boundary; mapped levels above are passed through. */
    CHECK_EQ(adm_alert_update(&state, INT32_C(15000)), ADM_ALERT_WARNING);
    CHECK(state.exceedance_latched);
    CHECK_EQ(adm_alert_update(&state, INT32_C(14999)), ADM_ALERT_CAUTION);
    CHECK(state.exceedance_latched);
    CHECK_EQ(adm_alert_update(&state, INT32_C(11801)), ADM_ALERT_CAUTION);
    CHECK(state.exceedance_latched);
    CHECK_EQ(adm_alert_update(&state, INT32_C(11800)), ADM_ALERT_NONE);
    CHECK(!state.exceedance_latched);

    /* A continuing warning stays warning; a NULL state returns the fail-safe advisory. */
    CHECK_EQ(adm_alert_update(&state, INT32_MAX), ADM_ALERT_WARNING);
    CHECK(state.exceedance_latched);
    CHECK_EQ(adm_alert_update(&state, INT32_MAX), ADM_ALERT_WARNING);
    CHECK(state.exceedance_latched);
    CHECK_EQ(adm_alert_update(NULL, INT32_C(20000)), ADM_ALERT_WARNING);
}

static void test_fault_counter(void)
{
    CHECK_EQ(ADM_FAULT_COUNT_MAX, 255);
    CHECK_EQ(adm_fault_count_step(UINT8_C(0)), 1);
    CHECK_EQ(adm_fault_count_step(UINT8_C(1)), 2);
    CHECK_EQ(adm_fault_count_step(UINT8_C(253)), 254);
    CHECK_EQ(adm_fault_count_step(UINT8_C(254)), 255);
    CHECK_EQ(adm_fault_count_step(UINT8_C(255)), 255);
    CHECK_EQ(adm_fault_count_step(UINT8_C(255)), 255);

    uint8_t counter = UINT8_C(0);
    for (unsigned i = 0u; i < 1000u; ++i) {
        counter = adm_fault_count_step(counter);
    }
    CHECK_EQ(counter, 255);

    adm_health_state_t state = {UINT8_C(255), UINT8_C(4), true};
    adm_fault_count_clear(&state);
    CHECK_EQ(state.fault_count, 0);
    CHECK_EQ(state.recovery_count, 0);
    CHECK(state.fault_latched);
    adm_fault_count_clear(NULL);
}

static void test_health_fault_latch(void)
{
    adm_health_state_t state = {UINT8_C(0), UINT8_C(0), false};

    /* Two invalid cycles are below threshold; the state is still healthy. */
    CHECK(adm_health_update(&state, false));
    CHECK_EQ(state.fault_count, 1);
    CHECK(!state.fault_latched);
    CHECK(adm_health_update(&state, false));
    CHECK_EQ(state.fault_count, 2);
    CHECK(!state.fault_latched);

    /* Third consecutive invalid cycle latches the fault. */
    CHECK(!adm_health_update(&state, false));
    CHECK_EQ(state.fault_count, 3);
    CHECK(state.fault_latched);

    /* Further invalid cycles do not clear the latch and keep counting. */
    CHECK(!adm_health_update(&state, false));
    CHECK_EQ(state.fault_count, 4);
    CHECK(state.fault_latched);

    /* A valid cycle before the threshold clears the consecutive-invalid count. */
    adm_health_state_t reset_state = {UINT8_C(0), UINT8_C(0), false};
    CHECK(adm_health_update(&reset_state, false));
    CHECK_EQ(reset_state.fault_count, 1);
    CHECK(adm_health_update(&reset_state, true));
    CHECK_EQ(reset_state.fault_count, 0);
    CHECK_EQ(reset_state.recovery_count, 0);
    CHECK(!reset_state.fault_latched);
    CHECK(adm_health_update(&reset_state, false));
    CHECK_EQ(reset_state.fault_count, 1);
    CHECK(!reset_state.fault_latched);

    CHECK(!adm_health_update(NULL, true));
    CHECK(!adm_health_update(NULL, false));

    /* init clears a dirty state, including a latched fault. */
    adm_health_state_t dirty = {UINT8_C(200), UINT8_C(4), true};
    adm_health_init(&dirty);
    CHECK_EQ(dirty.fault_count, 0);
    CHECK_EQ(dirty.recovery_count, 0);
    CHECK(!dirty.fault_latched);
    adm_health_init(NULL);
}

static void test_health_recovery(void)
{
    adm_health_state_t state = {UINT8_C(0), UINT8_C(0), false};
    CHECK(!adm_health_recover(&state));
    CHECK_EQ(state.fault_count, 0);
    CHECK_EQ(state.recovery_count, 0);
    CHECK(!state.fault_latched);
    CHECK(!adm_health_recover(NULL));

    /* Latch a fault through the top-level health update. */
    CHECK(adm_health_update(&state, false));
    CHECK(adm_health_update(&state, false));
    CHECK(!adm_health_update(&state, false));
    CHECK(state.fault_latched);
    CHECK_EQ(state.fault_count, 3);
    CHECK_EQ(state.recovery_count, 0);

    for (uint8_t cycle = UINT8_C(1); cycle < UINT8_C(5); ++cycle) {
        CHECK(!adm_health_recover(&state));
        CHECK(state.fault_latched);
        CHECK_EQ(state.recovery_count, cycle);
        CHECK_EQ(state.fault_count, 3);
    }

    /* The fifth consecutive valid recovery call clears latch and both counters. */
    CHECK(adm_health_recover(&state));
    CHECK(!state.fault_latched);
    CHECK_EQ(state.fault_count, 0);
    CHECK_EQ(state.recovery_count, 0);

    /* A further recovery call on the healthy state is a no-op false. */
    CHECK(!adm_health_recover(&state));
    CHECK_EQ(state.fault_count, 0);
    CHECK_EQ(state.recovery_count, 0);
    CHECK(!state.fault_latched);

    /* Any invalid cycle resets the partial recovery run. */
    adm_health_state_t broken = {UINT8_C(0), UINT8_C(0), false};
    CHECK(adm_health_update(&broken, false));
    CHECK(adm_health_update(&broken, false));
    CHECK(!adm_health_update(&broken, false));
    CHECK(!adm_health_update(&broken, true));  /* valid #1 while latched */
    CHECK(!adm_health_update(&broken, true));  /* valid #2 while latched */
    CHECK_EQ(broken.recovery_count, 2);
    CHECK(broken.fault_latched);
    CHECK(!adm_health_update(&broken, false)); /* invalid resets the run */
    CHECK_EQ(broken.recovery_count, 0);
    CHECK_EQ(broken.fault_count, 4);
    CHECK(broken.fault_latched);

    for (unsigned cycle = 1u; cycle <= 4u; ++cycle) {
        CHECK(!adm_health_update(&broken, true));
        CHECK_EQ(broken.recovery_count, cycle);
        CHECK(broken.fault_latched);
    }
    CHECK(adm_health_update(&broken, true));  /* fifth consecutive valid clears */
    CHECK(!broken.fault_latched);
    CHECK_EQ(broken.fault_count, 0);
    CHECK_EQ(broken.recovery_count, 0);
}

static void test_safe_output_and_power_on(void)
{
    adm_output_t output = {true, INT32_C(13809), INT32_C(6000), ADM_ALERT_CAUTION};
    adm_output_set_safe(&output);
    CHECK(!output.valid);
    CHECK_EQ(output.altitude_ft, 0);
    CHECK_EQ(output.vertical_speed_fpm, 0);
    CHECK_EQ(output.alert_level, ADM_ALERT_WARNING);
    adm_output_set_safe(&output);
    CHECK(!output.valid);
    CHECK_EQ(output.altitude_ft, 0);
    CHECK_EQ(output.vertical_speed_fpm, 0);
    CHECK_EQ(output.alert_level, ADM_ALERT_WARNING);
    adm_output_set_safe(NULL);

    adm_monitor_t monitor; /* deliberately uninitialised; init must establish safe state */
    adm_monitor_init(&monitor);
    const adm_output_t *published = adm_monitor_output(&monitor);
    CHECK(published != NULL);
    if (published != NULL) {
        CHECK(!published->valid);
        CHECK_EQ(published->altitude_ft, 0);
        CHECK_EQ(published->vertical_speed_fpm, 0);
        CHECK_EQ(published->alert_level, ADM_ALERT_WARNING);
    }
    CHECK_EQ(monitor.cycle_count, 0);
    CHECK_EQ(monitor.rejected_cycles, 0);
    CHECK_EQ(monitor.fault_cycles, 0);
    CHECK_EQ(monitor.health.fault_count, 0);
    CHECK_EQ(monitor.health.recovery_count, 0);
    CHECK(!monitor.health.fault_latched);
    CHECK(!monitor.alert.exceedance_latched);
    CHECK(!monitor.altitude.initialized);
    CHECK(adm_monitor_output(NULL) == NULL);
    adm_monitor_init(NULL);
    CHECK(!adm_monitor_step(NULL, UINT32_C(0), NULL));
}

static void test_watchdog_service_window(void)
{
    adm_watchdog_state_t watchdog;
    adm_watchdog_init(&watchdog, UINT32_C(1000));
    CHECK(!watchdog.serviced);
    CHECK(!watchdog.fault);
    CHECK(adm_watchdog_service(&watchdog, UINT32_C(1000)));
    CHECK(watchdog.serviced);
    CHECK(!watchdog.fault);
    CHECK_EQ(watchdog.last_service_ms, 1000);
    CHECK(adm_watchdog_service(&watchdog, UINT32_C(1040)));
    CHECK_EQ(watchdog.last_service_ms, 1040);
    CHECK(adm_watchdog_service(&watchdog, UINT32_C(1140)));
    CHECK_EQ(watchdog.last_service_ms, 1140);
    CHECK(!adm_watchdog_service(&watchdog, UINT32_C(1179))); /* 39 ms: early */
    CHECK(watchdog.fault);
    CHECK_EQ(watchdog.last_service_ms, 1140);
    CHECK(!adm_watchdog_service(&watchdog, UINT32_C(1240))); /* sticky fault */
    CHECK(watchdog.fault);
    CHECK_EQ(watchdog.last_service_ms, 1140);

    /* Re-init clears the sticky fault; first service has a [0,100] ms startup window. */
    adm_watchdog_init(&watchdog, UINT32_C(5000));
    CHECK(adm_watchdog_service(&watchdog, UINT32_C(5100)));
    CHECK(!watchdog.fault);
    CHECK_EQ(watchdog.last_service_ms, 5100);
    CHECK(adm_watchdog_service(&watchdog, UINT32_C(5200)));
    CHECK(!adm_watchdog_service(&watchdog, UINT32_C(5301))); /* 101 ms: timeout */
    CHECK(watchdog.fault);

    adm_watchdog_init(&watchdog, UINT32_C(5000));
    CHECK(!adm_watchdog_service(&watchdog, UINT32_C(5101)));
    CHECK(watchdog.fault);
    CHECK(!watchdog.serviced);
    CHECK_EQ(watchdog.last_service_ms, 5000);

    /* Counter wrap: 100 ms between accepted services spanning 2^32. */
    adm_watchdog_init(&watchdog, UINT32_C(0xFFFFFFF0));
    CHECK(adm_watchdog_service(&watchdog, UINT32_C(0xFFFFFFF0)));
    CHECK(adm_watchdog_service(&watchdog, UINT32_C(0x00000054)));
    CHECK(!watchdog.fault);
    CHECK_EQ(watchdog.last_service_ms, UINT32_C(0x00000054));

    CHECK(!adm_watchdog_service(NULL, UINT32_C(0)));
    adm_watchdog_init(NULL, UINT32_C(0));
}

static void test_config_crc(void)
{
    static const uint8_t check_vector[] = {
        (uint8_t)'1', (uint8_t)'2', (uint8_t)'3', (uint8_t)'4', (uint8_t)'5',
        (uint8_t)'6', (uint8_t)'7', (uint8_t)'8', (uint8_t)'9'
    };
    CHECK_EQ(adm_crc16_ccitt_false(check_vector, sizeof check_vector), 0x29B1);
    CHECK_EQ(adm_crc16_ccitt_false(NULL, 0u), 0xFFFF);

    /* Payload followed by its little-endian CRC. */
    uint8_t image[7] = {
        UINT8_C(0x41), UINT8_C(0x44), UINT8_C(0x4D), UINT8_C(0x01), UINT8_C(0x02),
        UINT8_C(0x00), UINT8_C(0x00)
    };
    const uint16_t crc = adm_crc16_ccitt_false(image, 5u);
    image[5] = (uint8_t)(crc & UINT16_C(0x00FF));
    image[6] = (uint8_t)((crc >> 8) & UINT16_C(0x00FF));
    CHECK(adm_config_crc_valid(image, sizeof image));

    /* Any single-bit corruption of payload or checksum must fail. */
    image[2] = (uint8_t)(image[2] ^ UINT8_C(0x01));
    CHECK(!adm_config_crc_valid(image, sizeof image));
    image[2] = (uint8_t)(image[2] ^ UINT8_C(0x01));
    CHECK(adm_config_crc_valid(image, sizeof image));
    image[5] = (uint8_t)(image[5] ^ UINT8_C(0x80));
    CHECK(!adm_config_crc_valid(image, sizeof image));

    /* The checksum is little-endian; a byte-swapped field is rejected. */
    image[5] = (uint8_t)((crc >> 8) & UINT16_C(0x00FF));
    image[6] = (uint8_t)(crc & UINT16_C(0x00FF));
    CHECK(!adm_config_crc_valid(image, sizeof image));

    /* Too short or absent images have no valid checksum. */
    static const uint8_t tiny[2] = {UINT8_C(0x00), UINT8_C(0x00)};
    static const uint8_t one_byte[1] = {UINT8_C(0x00)};
    CHECK(!adm_config_crc_valid(NULL, sizeof image));
    CHECK(!adm_config_crc_valid(one_byte, sizeof one_byte));
    CHECK(!adm_config_crc_valid(tiny, 1u));
}

static void test_monitor_step(void)
{
    adm_monitor_t monitor;
    adm_monitor_init(&monitor);
    const adm_output_t *output = adm_monitor_output(&monitor);
    CHECK(output != NULL);
    if (output == NULL) {
        return;
    }

    /* First valid cycle: direct altitude, zero vertical speed, mapped alert. */
    adm_pressure_sample_t sample = {UINT32_C(1000), INT32_C(2047)};
    const int32_t first_target = target_for_raw_counts(INT32_C(2047));
    CHECK(adm_monitor_step(&monitor, UINT32_C(1000), &sample));
    CHECK(output->valid);
    CHECK_EQ(output->altitude_ft, first_target);
    CHECK_EQ(output->vertical_speed_fpm, 0);
    CHECK_EQ(output->alert_level, ADM_ALERT_CAUTION);
    CHECK_EQ(monitor.cycle_count, 1);
    CHECK_EQ(monitor.rejected_cycles, 0);
    CHECK_EQ(monitor.fault_cycles, 0);
    CHECK(!monitor.health.fault_latched);
    CHECK(memcmp(output, &monitor.output, sizeof *output) == 0);

    /* Second fresh sample requesting a large climb is rate limited to 10 ft / 100 ms. */
    sample.timestamp_ms = UINT32_C(1100);
    sample.raw_counts = INT32_C(1000);
    CHECK(adm_monitor_step(&monitor, UINT32_C(1100), &sample));
    CHECK(output->valid);
    CHECK_EQ(output->altitude_ft, first_target + 10);
    CHECK_EQ(output->vertical_speed_fpm, 6000);
    CHECK_EQ(output->alert_level, ADM_ALERT_CAUTION);
    CHECK_EQ(monitor.altitude.altitude_ft, first_target + 10);
    CHECK(monitor.alert.exceedance_latched);

    /* A stale sample publishes fixed fail-safe output immediately and counts a fault. */
    sample.timestamp_ms = UINT32_C(1000);
    CHECK(!adm_monitor_step(&monitor, UINT32_C(1201), &sample));
    CHECK(!output->valid);
    CHECK_EQ(output->altitude_ft, 0);
    CHECK_EQ(output->vertical_speed_fpm, 0);
    CHECK_EQ(output->alert_level, ADM_ALERT_WARNING);
    CHECK_EQ(monitor.rejected_cycles, 1);
    CHECK_EQ(monitor.health.fault_count, 1);
    CHECK(!monitor.health.fault_latched);
    CHECK_EQ(monitor.altitude.altitude_ft, first_target + 10); /* tracker not updated by rejected cycle */
    CHECK_EQ(monitor.cycle_count, 3);

    /* Next fresh valid cycle clears the transient fault count and publishes again. */
    sample.timestamp_ms = UINT32_C(1300);
    sample.raw_counts = INT32_C(1000);
    CHECK(adm_monitor_step(&monitor, UINT32_C(1300), &sample));
    CHECK(output->valid);
    CHECK_EQ(output->altitude_ft, first_target + 30);
    CHECK_EQ(output->vertical_speed_fpm, 6000);
    CHECK_EQ(monitor.health.fault_count, 0);
    CHECK(!monitor.health.fault_latched);
    CHECK_EQ(monitor.rejected_cycles, 1);
    CHECK_EQ(monitor.cycle_count, 4);

    /* A raw out-of-range sample on a separate healthy monitor follows the same safe path. */
    adm_monitor_t bad;
    adm_monitor_init(&bad);
    adm_pressure_sample_t bad_sample = {UINT32_C(0), INT32_C(399)};
    CHECK(!adm_monitor_step(&bad, UINT32_C(0), &bad_sample));
    CHECK(!bad.output.valid);
    CHECK_EQ(bad.output.alert_level, ADM_ALERT_WARNING);
    CHECK_EQ(bad.rejected_cycles, 1);
    CHECK_EQ(bad.health.fault_count, 1);
    CHECK(!bad.health.fault_latched);
    CHECK(!adm_monitor_step(&bad, UINT32_C(1), NULL));
    CHECK_EQ(bad.output.alert_level, ADM_ALERT_WARNING);
    CHECK_EQ(bad.health.fault_count, 2);
    CHECK(!bad.health.fault_latched);
    CHECK_EQ(bad.rejected_cycles, 2);
}

static void test_monitor_fault_and_recovery(void)
{
    adm_monitor_t monitor;
    adm_monitor_init(&monitor);
    const int32_t first_target = target_for_raw_counts(INT32_C(1000));

    /* Start with one valid sample; raw 1000 produces a pressure altitude in the WARNING band. */
    adm_pressure_sample_t sample = {UINT32_C(0), INT32_C(1000)};
    CHECK(adm_monitor_step(&monitor, UINT32_C(0), &sample));
    CHECK(monitor.output.valid);
    CHECK_EQ(monitor.output.altitude_ft, first_target);
    CHECK_EQ(monitor.output.alert_level, ADM_ALERT_WARNING);

    /* Three missing samples in a row latch the health fault on the third. */
    for (unsigned cycle = 1u; cycle <= 3u; ++cycle) {
        CHECK(!adm_monitor_step(&monitor, cycle * UINT32_C(100), NULL));
        CHECK(!monitor.output.valid);
        CHECK_EQ(monitor.output.alert_level, ADM_ALERT_WARNING);
    }
    CHECK(monitor.health.fault_latched);
    CHECK_EQ(monitor.health.fault_count, 3);
    CHECK_EQ(monitor.rejected_cycles, 3);
    CHECK_EQ(monitor.fault_cycles, 1);
    CHECK(!monitor.alert.exceedance_latched);

    /* Interrupt the recovery run once to show that the five valid cycles must be consecutive. */
    sample.timestamp_ms = UINT32_C(400);
    sample.raw_counts = INT32_C(2047);
    CHECK(!adm_monitor_step(&monitor, UINT32_C(400), &sample)); /* recovery count 1 */
    CHECK(!monitor.output.valid);
    CHECK_EQ(monitor.health.recovery_count, 1);
    CHECK(monitor.health.fault_latched);
    CHECK(!adm_monitor_step(&monitor, UINT32_C(500), NULL)); /* invalid resets the run */
    CHECK_EQ(monitor.health.recovery_count, 0);
    CHECK_EQ(monitor.health.fault_count, 4);
    CHECK(monitor.health.fault_latched);
    CHECK_EQ(monitor.fault_cycles, 3);

    /* Five consecutive valid cycles: only the fifth publishes again. */
    for (unsigned cycle = 1u; cycle <= 5u; ++cycle) {
        const uint32_t now_ms = UINT32_C(600) + (cycle * UINT32_C(100));
        sample.timestamp_ms = now_ms;
        sample.raw_counts = INT32_C(2047);
        const bool published = adm_monitor_step(&monitor, now_ms, &sample);
        if (cycle < 5u) {
            CHECK(!published);
            CHECK(!monitor.output.valid);
            CHECK_EQ(monitor.output.alert_level, ADM_ALERT_WARNING);
            CHECK(monitor.health.fault_latched);
            CHECK_EQ(monitor.health.recovery_count, cycle);
        } else {
            CHECK(published);
            CHECK(monitor.output.valid);
            CHECK(!monitor.health.fault_latched);
            CHECK_EQ(monitor.health.fault_count, 0);
            CHECK_EQ(monitor.health.recovery_count, 0);
            CHECK_EQ(monitor.output.alert_level, ADM_ALERT_WARNING);
            CHECK(monitor.alert.exceedance_latched);
        }
    }
    /*
     * The internal altitude tracker kept following accepted samples while the
     * output was fail-safe. Starting at first_target it descends toward the raw
     * 2047 target in these bounded steps: 40 ft at t=400 ms, 30 ft at t=700 ms
     * (300 ms gap), then 10 ft at each of t=800, 900, 1000 and 1100 ms. The
     * fifth recovered cycle therefore publishes first_target - 110 ft.
     */
    CHECK_EQ(monitor.output.altitude_ft, first_target - INT32_C(110));
    CHECK_EQ(monitor.output.vertical_speed_fpm, -6000);
    CHECK_EQ(monitor.rejected_cycles, 4);
    CHECK_EQ(monitor.fault_cycles, 7);
    CHECK_EQ(monitor.cycle_count, 11);
}

typedef struct {
    const char *name;
    void (*run)(void);
} test_case_t;

int main(void)
{
    static const test_case_t tests[] = {
        {"timestamp_freshness (LLR-001)", test_timestamp_freshness},
        {"pressure_raw_range (LLR-002)", test_pressure_raw_range},
        {"raw_counts_to_pressure_transfer (helper)", test_raw_counts_to_pressure_transfer},
        {"pressure_altitude_ISA (LLR-003)", test_pressure_altitude},
        {"altitude_rate_limit (LLR-004)", test_altitude_rate_limit},
        {"altitude_step (LLR-003/004)", test_altitude_step},
        {"alert_level (LLR-011)", test_alert_level},
        {"alert_hysteresis (LLR-005/011)", test_alert_hysteresis},
        {"fault_counter (LLR-006)", test_fault_counter},
        {"health_fault_latch (LLR-007)", test_health_fault_latch},
        {"health_recovery (LLR-012)", test_health_recovery},
        {"safe_output_and_power_on (LLR-010)", test_safe_output_and_power_on},
        {"watchdog_service_window (gap 008 related)", test_watchdog_service_window},
        {"config_crc (gap 009 related)", test_config_crc},
        {"monitor_step integration", test_monitor_step},
        {"monitor_fault_and_recovery integration", test_monitor_fault_and_recovery}
    };

    printf("ADM synthetic demo self-test\n");
    for (size_t i = 0u; i < (sizeof tests / sizeof tests[0]); ++i) {
        const unsigned failures_before = g_failures;
        tests[i].run();
        printf("[%s] %s\n", (g_failures == failures_before) ? "PASS" : "FAIL", tests[i].name);
    }

    printf("%u checks, %u failure(s), %zu test groups\n", g_checks, g_failures,
           sizeof tests / sizeof tests[0]);
    return (g_failures == 0u) ? EXIT_SUCCESS : EXIT_FAILURE;
}
