/**
 * @file adm_config.c
 * @brief Synthetic configuration-image CRC-16/CCITT-FALSE check for the ADM demo.
 * @details SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
 *
 * Provides a table-free bitwise CRC implementation and a small helper that
 * compares the computed CRC with a little-endian checksum appended to a byte
 * image.
 */
#include "adm.h"

/**
 * @brief Compute CRC-16/CCITT-FALSE over a byte buffer, bit by bit.
 * @details Parameters: generating polynomial 0x1021, initial register value
 *          0xFFFF, input bytes processed most-significant bit first with no
 *          reflection, and no final XOR (0x0000). The routine uses a small
 *          bitwise loop rather than a lookup table so that its code size is
 *          constant. A NULL data pointer is treated as an empty buffer, returning
 *          the initial register value 0xFFFF. The standard check vector is
 *          CRC("123456789") = 0x29B1.
 * @param data Pointer to the first byte to check; may be NULL only when treated as empty.
 * @param length Number of bytes to process, starting at data.
 * @return The 16-bit CRC register value after processing all length bytes.
 */
uint16_t adm_crc16_ccitt_false(const uint8_t *data, size_t length)
{
    uint16_t crc = UINT16_C(0xFFFF);

    if (data == NULL) {
        return crc;
    }

    for (size_t index = 0u; index < length; ++index) {
        crc = (uint16_t)(crc ^ (uint16_t)((uint16_t)data[index] << 8));

        for (unsigned bit = 0u; bit < 8u; ++bit) {
            if ((crc & UINT16_C(0x8000)) != UINT16_C(0)) {
                crc = (uint16_t)((uint16_t)(crc << 1) ^ UINT16_C(0x1021));
            } else {
                crc = (uint16_t)(crc << 1);
            }
        }
    }

    return crc;
}

/**
 * @brief Validate a configuration image whose final two bytes hold its little-endian CRC.
 * @details The image layout is [payload bytes][checksum low byte][checksum high byte].
 *          The stored checksum is reconstructed as
 *          config_image[length-2] | (config_image[length-1] << 8). The computed
 *          value is CRC-16/CCITT-FALSE over exactly the first length-2 payload
 *          bytes using the parameters documented on adm_crc16_ccitt_false().
 *          The function returns true only when the two 16-bit values are equal.
 *          A NULL image or an image shorter than 2 bytes fails validation (returns
 *          false) because it cannot contain both payload and checksum. On failure
 *          the caller is expected to reject the table and keep using the safe
 *          default configuration; this helper itself only reports the verdict.
 * @param config_image Complete configuration image, payload followed by its CRC.
 * @param length Total image length in bytes, including the trailing 2 CRC bytes.
 * @return true when length >= 2 and the stored little-endian CRC equals the computed CRC.
 */
bool adm_config_crc_valid(const uint8_t *config_image, size_t length)
{
    if ((config_image == NULL) || (length < 2u)) {
        return false;
    }

    const size_t payload_length = length - 2u;
    const uint16_t computed_crc = adm_crc16_ccitt_false(config_image, payload_length);
    const uint16_t stored_crc =
        (uint16_t)((uint16_t)config_image[payload_length] |
                   (uint16_t)((uint16_t)config_image[payload_length + 1u] << 8));

    return computed_crc == stored_crc;
}
