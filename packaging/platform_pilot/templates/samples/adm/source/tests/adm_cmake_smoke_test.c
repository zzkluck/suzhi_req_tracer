/**
 * @file adm_cmake_smoke_test.c
 * @brief Synthetic host smoke test for the CMake-import demonstration.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * Compiled only into the separate adm_tests executable when the preset
 * adm-with-tests sets ADM_BUILD_TESTS=ON. This is test code, not product
 * evidence. TraceWeave's default production scope excludes the adm_tests
 * target and this file even though CMake really configured them.
 */
#include "adm.h"

#include <stdio.h>
#include <stdint.h>

/**
 * @brief Smoke-check timestamp freshness boundaries for the synthetic ADM.
 * @details Test-side helper, deliberately tagged so a regression test can
 *          prove that including test targets would add a valid label location.
 *          This is not a product code location and must not count in the
 *          default production evidence scope.
 * @satisfies SSY-LLR-001
 */
static int check_timestamp_boundaries(void)
{
    int failures = 0;

    if (adm_timestamp_is_fresh(1000u, 1000u) == false) {
        ++failures;
    }
    if (adm_timestamp_is_fresh(1100u, 1000u) == false) {
        ++failures;
    }
    if (adm_timestamp_is_fresh(1101u, 1000u) != false) {
        ++failures;
    }
    /* Counter wrap: now - 100 ms and now - 101 ms are the 100 ms fresh
     * boundary and the first stale sample on the other side of wrap. */
    if (adm_timestamp_is_fresh(10u, UINT32_MAX - 89u) == false) {
        ++failures;
    }
    if (adm_timestamp_is_fresh(10u, UINT32_MAX - 90u) != false) {
        ++failures;
    }
    return failures;
}

static int check_raw_range(void)
{
    int failures = 0;

    if (adm_pressure_raw_in_range(400) == false) {
        ++failures;
    }
    if (adm_pressure_raw_in_range(3800) == false) {
        ++failures;
    }
    if (adm_pressure_raw_in_range(399) != false) {
        ++failures;
    }
    if (adm_pressure_raw_in_range(3801) != false) {
        ++failures;
    }
    return failures;
}

int main(void)
{
    int failures = 0;

    failures += check_timestamp_boundaries();
    failures += check_raw_range();

    if (failures != 0) {
        (void)fprintf(stderr, "ADM CMake smoke test: FAIL (%d checks)\n", failures);
        return 1;
    }
    (void)printf("ADM CMake smoke test: PASS (synthetic demo)\n");
    return 0;
}
