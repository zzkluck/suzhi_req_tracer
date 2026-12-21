/* SSY TraceWeave synthetic GTest traceability demo. NOT aviation evidence. */
/** @satisfies SSY-LLR-003 */
int demo_clamp_altitude(int value) { return value < 0 ? 0 : (value > 50000 ? 50000 : value); }

/** @satisfies SSY-LLR-004 */
int demo_altitude_lower_bound(void) { return 0; }

/** @satisfies SSY-LLR-005 */
int demo_raise_alert(int altitude) { return altitude >= 40000; }
