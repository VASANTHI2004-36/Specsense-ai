<!-- page: 1 -->
# ESP32-WROOM-32 Hardware Reference Summary

The ESP32-WROOM-32 is a dual-core Xtensa 32-bit LX6 microcontroller running up to 240 MHz with integrated 2.4 GHz Wi-Fi (802.11 b/g/n) and Bluetooth v4.2 BR/EDR and BLE.

Operating Supply Voltage: The module operates between 3.0 V and 3.6 V DC, with a recommended nominal supply of 3.3 V. All GPIO pins operate at 3.3 V logic and are not 5 V tolerant; feeding 5 V directly to a GPIO pin can permanently damage the chip.

Memory Specifications: Standard modules include 520 KB of internal SRAM, 448 KB of ROM for booting and core functions, and 4 MB of external SPI flash storage.

<!-- page: 2 -->
# GPIO, ADC, and Power Modes

ADC Channels: The ESP32 provides two 12-bit SAR ADC units (ADC1 and ADC2). ADC1 channels (GPIO32 to GPIO39) can be used safely while Wi-Fi is active. ADC2 channels cannot be used concurrently with Wi-Fi because the Wi-Fi driver shares the ADC2 hardware block.

Input-Only Pins: GPIO34, GPIO35, GPIO36 (VP), and GPIO39 (VN) are input-only pins and do not have internal pull-up or pull-down resistors.

Deep-Sleep Power Consumption: In deep-sleep mode with only the ULP coprocessor or RTC timer active, current draw drops to approximately 10 microamperes (10 uA). Active Wi-Fi transmission peaks can reach 240 mA, so the 3.3 V regulator should be rated for at least 500 mA.

<!-- page: 3 -->
# Communication Interfaces and Flashing

Peripheral Buses: The ESP32 exposes 3 UART interfaces, 2 I2C buses, 4 SPI controllers (2 general-purpose for user peripherals), and 16 LED PWM channels for motor or dimming control.

Boot and Strapping Pins: GPIO0 controls flashing mode; pulling GPIO0 LOW during reset enters UART bootloader mode for uploading firmware. GPIO2 must remain floating or LOW during flashing.

Brownout Protection: A built-in brownout detector triggers a system reset if supply voltage sags below approximately 2.43 V during high-current Wi-Fi bursts. Add a 10 uF electrolytic capacitor across EN and GND if automatic flashing fails on certain dev boards.
