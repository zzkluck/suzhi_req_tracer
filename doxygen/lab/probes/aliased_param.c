/**
 * @brief Parameterized alias probe: braced single ID.
 * @satisfies{SSY-LLR-001}
 */
int param_braced_one(void)
{
    return 0;
}

/**
 * @brief Parameterized alias probe: braces, comma, two tokens.
 * @satisfies{SSY-LLR-002,SSY-LLR-003}
 */
int param_braced_comma(void)
{
    return 0;
}

/**
 * @brief Parameterized alias probe: braces, spaces, two tokens.
 * @satisfies{SSY-LLR-004 SSY-LLR-005}
 */
int param_braced_space(void)
{
    return 0;
}

/**
 * @brief Parameterized alias probe: unbraced form.
 * @satisfies SSY-LLR-006 SSY-LLR-007
 */
int param_unbraced(void)
{
    return 0;
}

/**
 * @brief Parameterized alias probe: braced form plus trailing prose.
 * @satisfies{SSY-LLR-008} explanatory text
 */
int param_trailing(void)
{
    return 0;
}
