/**
 * @brief Alias syntax probes.
 * @satisfies SSY-LLR-001
 */
int alias_one(void)
{
    return 0;
}

/**
 * @brief Multiple IDs separated by spaces.
 * @satisfies SSY-LLR-002 SSY-LLR-003
 */
int alias_space(void)
{
    return 0;
}

/**
 * @brief Multiple IDs separated by comma and space.
 * @satisfies SSY-LLR-004, SSY-LLR-005
 */
int alias_comma_space(void)
{
    return 0;
}

/**
 * @brief Multiple IDs separated by a tight comma.
 * @satisfies SSY-LLR-006,SSY-LLR-007
 */
int alias_tight_comma(void)
{
    return 0;
}

/**
 * @brief Multiple directives on separate lines.
 * @satisfies SSY-LLR-008
 * @satisfies SSY-LLR-009
 */
int alias_two_directives(void)
{
    return 0;
}

/**
 * @brief Two directives on one physical line.
 * @satisfies SSY-LLR-010 @satisfies SSY-LLR-011
 */
int alias_same_line(void)
{
    return 0;
}

/**
 * @brief A directive with a continuation line.
 * @satisfies SSY-LLR-012
 *   SSY-LLR-013
 */
int alias_continuation(void)
{
    return 0;
}

/**
 * @brief A backslash-form directive.
 * \satisfies SSY-LLR-014
 */
int alias_backslash(void)
{
    return 0;
}

/**
 * @brief Empty and misspelled directives for warning probes.
 * @satisfies
 * @satisfys SSY-LLR-090
 */
int alias_bad(void)
{
    return 0;
}
