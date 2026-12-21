/**
 * @brief Native requirement probes: reference forms.
 * @satisfies SSY-LLR-001 (monitoring implementation)
 * @satisfies SSY-LLR-002
 */
int native_two_lines(void)
{
    return 0;
}

/**
 * @brief Native comma-separated reference probe.
 * @satisfies SSY-LLR-003, SSY-LLR-004
 */
int native_comma(void)
{
    return 0;
}

/**
 * @brief Native space-separated reference probe.
 * @satisfies SSY-LLR-005 SSY-LLR-006
 */
int native_space(void)
{
    return 0;
}

/**
 * @brief Native backslash reference probe.
 * \satisfies SSY-LLR-007
 */
int native_backslash(void)
{
    return 0;
}

/**
 * @brief Native comment-only satisfies probe (not attached to a symbol).
 * @satisfies SSY-LLR-008
 */

/**
 * @brief Native reference probe using an undeclared requirement.
 * @satisfies SSY-LLR-999
 */
int native_unknown_ref(void)
{
    return 0;
}
