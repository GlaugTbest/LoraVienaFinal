/**
 * Firmware base da placa transmissora.
 *
 * Este arquivo foi recriado para restaurar a estrutura de firmware
 * e manter o mesmo protocolo esperado pelo receptor:
 * "PH:<valor>,TEMP:<valor>"
 *
 * Ajuste a leitura dos sensores nas funcoes `read_ph()` e `read_temp()`.
 */

#include <stdio.h>
#include <string.h>
#include <stdbool.h>
#include <stdint.h>
#include "pico/stdlib.h"
#include "hardware/spi.h"
#include "hardware/gpio.h"

#define LORA_MISO   16
#define LORA_CS     17
#define LORA_SCK    18
#define LORA_MOSI   19
#define LORA_RESET  20
#define LORA_DIO0   21
#define DS18B20_PIN 1
#define SPI_PORT    spi0

#define DS18B20_CMD_SKIP_ROM        0xCC
#define DS18B20_CMD_CONVERT_T       0x44
#define DS18B20_CMD_READ_SCRATCHPAD 0xBE
#define DS18B20_SCRATCHPAD_LEN      9

#define REG_FIFO             0x00
#define REG_OP_MODE          0x01
#define REG_FRF_MSB          0x06
#define REG_FRF_MID          0x07
#define REG_FRF_LSB          0x08
#define REG_PA_CONFIG        0x09
#define REG_FIFO_ADDR_PTR    0x0D
#define REG_FIFO_TX_BASE     0x0E
#define REG_IRQ_FLAGS        0x12
#define REG_PAYLOAD_LENGTH   0x22
#define REG_MODEM_CONFIG_1   0x1D
#define REG_MODEM_CONFIG_2   0x1E
#define REG_MODEM_CONFIG_3   0x26
#define REG_PREAMBLE_MSB     0x20
#define REG_PREAMBLE_LSB     0x21
#define REG_PA_DAC           0x4D
#define REG_OCP              0x0B
#define REG_LNA              0x0C

#define MODE_LONG_RANGE_MODE 0x80
#define MODE_SLEEP           0x00
#define MODE_STDBY           0x01
#define MODE_TX              0x03

#define IRQ_TX_DONE_MASK     0x08

static inline void lora_select(void)   { gpio_put(LORA_CS, 0); }
static inline void lora_deselect(void) { gpio_put(LORA_CS, 1); }

static void ds18b20_bus_init(void) {
    gpio_init(DS18B20_PIN);
    gpio_pull_up(DS18B20_PIN);
    gpio_set_dir(DS18B20_PIN, GPIO_IN);
}

static inline void ds18b20_drive_low(void) {
    gpio_set_dir(DS18B20_PIN, GPIO_OUT);
    gpio_put(DS18B20_PIN, 0);
}

static inline void ds18b20_release_bus(void) {
    gpio_set_dir(DS18B20_PIN, GPIO_IN);
}

static bool ds18b20_reset(void) {
    ds18b20_drive_low();
    busy_wait_us_32(480);
    ds18b20_release_bus();
    busy_wait_us_32(70);

    bool presence_detected = !gpio_get(DS18B20_PIN);
    busy_wait_us_32(410);
    return presence_detected;
}

static void ds18b20_write_bit(bool bit_value) {
    ds18b20_drive_low();
    if (bit_value) {
        busy_wait_us_32(6);
        ds18b20_release_bus();
        busy_wait_us_32(64);
    } else {
        busy_wait_us_32(60);
        ds18b20_release_bus();
        busy_wait_us_32(10);
    }
}

static bool ds18b20_read_bit(void) {
    ds18b20_drive_low();
    busy_wait_us_32(6);
    ds18b20_release_bus();
    busy_wait_us_32(9);

    bool bit_value = gpio_get(DS18B20_PIN);
    busy_wait_us_32(55);
    return bit_value;
}

static void ds18b20_write_byte(uint8_t value) {
    for (int bit = 0; bit < 8; bit++) {
        ds18b20_write_bit((value >> bit) & 0x01);
    }
}

static uint8_t ds18b20_read_byte(void) {
    uint8_t value = 0;
    for (int bit = 0; bit < 8; bit++) {
        if (ds18b20_read_bit()) {
            value |= (uint8_t)(1u << bit);
        }
    }
    return value;
}

static uint8_t ds18b20_crc8(const uint8_t *data, size_t len) {
    uint8_t crc = 0;

    for (size_t i = 0; i < len; i++) {
        uint8_t inbyte = data[i];
        for (int bit = 0; bit < 8; bit++) {
            uint8_t mix = (crc ^ inbyte) & 0x01;
            crc >>= 1;
            if (mix) {
                crc ^= 0x8C;
            }
            inbyte >>= 1;
        }
    }

    return crc;
}

static uint8_t lora_read(uint8_t reg) {
    uint8_t tx[2] = { reg & 0x7F, 0x00 };
    uint8_t rx[2] = { 0 };
    lora_select();
    spi_write_read_blocking(SPI_PORT, tx, rx, 2);
    lora_deselect();
    return rx[1];
}

static void lora_write(uint8_t reg, uint8_t val) {
    uint8_t tx[2] = { reg | 0x80, val };
    lora_select();
    spi_write_blocking(SPI_PORT, tx, 2);
    lora_deselect();
}

static void lora_reset_hw(void) {
    gpio_put(LORA_RESET, 0);
    sleep_ms(10);
    gpio_put(LORA_RESET, 1);
    sleep_ms(10);
}

static void lora_setup(uint64_t frequency) {
    spi_init(SPI_PORT, 1000 * 1000);
    gpio_set_function(LORA_MISO, GPIO_FUNC_SPI);
    gpio_set_function(LORA_MOSI, GPIO_FUNC_SPI);
    gpio_set_function(LORA_SCK, GPIO_FUNC_SPI);

    gpio_init(LORA_CS);
    gpio_set_dir(LORA_CS, GPIO_OUT);
    lora_deselect();

    gpio_init(LORA_RESET);
    gpio_set_dir(LORA_RESET, GPIO_OUT);

    gpio_init(LORA_DIO0);
    gpio_set_dir(LORA_DIO0, GPIO_IN);

    lora_reset_hw();
    lora_write(REG_OP_MODE, MODE_LONG_RANGE_MODE | MODE_SLEEP);
    sleep_ms(10);

    uint64_t frf = (frequency << 19) / 32000000ULL;
    lora_write(REG_FRF_MSB, (frf >> 16) & 0xFF);
    lora_write(REG_FRF_MID, (frf >> 8) & 0xFF);
    lora_write(REG_FRF_LSB, frf & 0xFF);

    lora_write(REG_PA_CONFIG, 0xFF);
    lora_write(REG_PA_DAC, 0x87);
    lora_write(REG_OCP, 0x3F);
    lora_write(REG_LNA, 0x23);
    lora_write(REG_MODEM_CONFIG_1, 0x78);
    lora_write(REG_MODEM_CONFIG_2, 0xC4);
    lora_write(REG_MODEM_CONFIG_3, 0x0C);
    lora_write(REG_PREAMBLE_MSB, 0x00);
    lora_write(REG_PREAMBLE_LSB, 0x0C);
    lora_write(REG_FIFO_TX_BASE, 0x00);
    lora_write(REG_OP_MODE, MODE_LONG_RANGE_MODE | MODE_STDBY);
}

static bool lora_send_packet(const char *payload) {
    size_t len = strlen(payload);
    if (len == 0 || len > 255) {
        return false;
    }

    lora_write(REG_OP_MODE, MODE_LONG_RANGE_MODE | MODE_STDBY);
    lora_write(REG_FIFO_ADDR_PTR, 0x00);

    for (size_t i = 0; i < len; i++) {
        lora_write(REG_FIFO, (uint8_t)payload[i]);
    }

    lora_write(REG_PAYLOAD_LENGTH, (uint8_t)len);
    lora_write(REG_IRQ_FLAGS, 0xFF);
    lora_write(REG_OP_MODE, MODE_LONG_RANGE_MODE | MODE_TX);

    absolute_time_t timeout = make_timeout_time_ms(3000);
    while (absolute_time_diff_us(get_absolute_time(), timeout) > 0) {
        if (lora_read(REG_IRQ_FLAGS) & IRQ_TX_DONE_MASK) {
            lora_write(REG_IRQ_FLAGS, 0xFF);
            return true;
        }
        sleep_ms(5);
    }

    lora_write(REG_IRQ_FLAGS, 0xFF);
    return false;
}

static float read_ph(void) {
    return 7.10f;
}

static float read_temp(void) {
    uint8_t scratchpad[DS18B20_SCRATCHPAD_LEN] = {0};

    if (!ds18b20_reset()) {
        printf("[TEMP] DS18B20 nao respondeu ao reset\n");
        return -127.0f;
    }

    ds18b20_write_byte(DS18B20_CMD_SKIP_ROM);
    ds18b20_write_byte(DS18B20_CMD_CONVERT_T);

    absolute_time_t conversion_timeout = make_timeout_time_ms(800);
    while (absolute_time_diff_us(get_absolute_time(), conversion_timeout) > 0) {
        if (ds18b20_read_bit()) {
            break;
        }
        sleep_ms(10);
    }

    if (!ds18b20_reset()) {
        printf("[TEMP] DS18B20 nao respondeu para leitura\n");
        return -127.0f;
    }

    ds18b20_write_byte(DS18B20_CMD_SKIP_ROM);
    ds18b20_write_byte(DS18B20_CMD_READ_SCRATCHPAD);

    for (size_t i = 0; i < DS18B20_SCRATCHPAD_LEN; i++) {
        scratchpad[i] = ds18b20_read_byte();
    }

    if (ds18b20_crc8(scratchpad, DS18B20_SCRATCHPAD_LEN - 1) != scratchpad[8]) {
        printf("[TEMP] CRC invalido na leitura do DS18B20\n");
        return -127.0f;
    }

    int16_t raw_temperature = (int16_t)((scratchpad[1] << 8) | scratchpad[0]);
    return (float)raw_temperature / 16.0f;
}

int main() {
    stdio_init_all();
    sleep_ms(2000);

    printf("=== LoRa TX ===\n");
    ds18b20_bus_init();
    lora_setup(915000000ULL);

    while (true) {
        float ph = read_ph();
        float temp = read_temp();

        char payload[64];
        snprintf(payload, sizeof(payload), "PH:%.2f,TEMP:%.1f", ph, temp);

        if (lora_send_packet(payload)) {
            printf("[TX] %s\n", payload);
        } else {
            printf("[TX] Falha ao enviar pacote\n");
        }

        sleep_ms(5000);
    }

    return 0;
}
