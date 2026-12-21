/**
 * @brief Evaluate the fuel quantity input and drive the low-fuel output.
 * @satisfies SSY-LLR-003
 */
int fuel_monitor_update(int fuel_quantity)
{
    const int low_fuel_threshold = 12;

    return fuel_quantity >= 0 && fuel_quantity < low_fuel_threshold;
}
