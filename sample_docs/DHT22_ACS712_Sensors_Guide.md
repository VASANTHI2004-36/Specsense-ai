<!-- page: 1 -->
# DHT22 (AM2302) Temperature & Humidity Sensor

Operating Voltage and Wiring: The DHT22 operates from 3.3 V to 5.5 V DC and uses a single-bus digital protocol requiring one pull-up resistor (4.7 kOhm to 10 kOhm) between the DATA line and VCC for cable runs shorter than 20 meters.

Measurement Range and Accuracy: Temperature range is -40 C to +80 C with +/- 0.5 C typical accuracy. Relative humidity range is 0% to 100% RH with +/- 2% typical accuracy.

Sampling Rate Limit: The DHT22 can be polled at most once every 2 seconds (0.5 Hz). Reading more frequently than every 2 seconds returns stale cached data or checksum errors.

<!-- page: 2 -->
# HC-SR501 PIR Motion Sensor

Detection Principle: The HC-SR501 passive infrared (PIR) sensor detects changes in infrared radiation caused by moving warm bodies within a conical field of view up to 110 degrees and a maximum range of 7 meters.

Power and Logic Level: Input supply voltage is 4.5 V to 20 V DC (typically powered by 5 V). The digital OUT pin outputs 3.3 V HIGH when motion is detected and 0 V LOW when idle, making it directly compatible with ESP32 GPIO logic levels.

Timing Adjustments: Two onboard potentiometers adjust sensitivity (3 m to 7 m) and hold-time delay (roughly 3 seconds to 300 seconds). After power-up, allow 30 to 60 seconds for calibration before trusting motion triggers.

<!-- page: 3 -->
# ACS712 Hall-Effect Current Sensor

Variants and Sensitivity: The ACS712 measures AC or DC current using Hall-effect sensing and is offered in three common ranges: ACS712-05B (+/- 5 A, sensitivity 185 mV/A), ACS712-20A (+/- 20 A, sensitivity 100 mV/A), and ACS712-30A (+/- 30 A, sensitivity 66 mV/A).

Zero-Current Output and Interfacing: The module requires a 5 V supply and outputs VCC / 2 (2.5 V) at 0 A. Because the full output swing can reach up to 4.5 V, connecting ACS712 directly to an ESP32 ADC1 pin requires a voltage divider (for example, 10 kOhm and 20 kOhm) to keep the pin voltage below 3.3 V.

Noise Reduction: Current measurements on AC loads should sample at least one full 50 Hz or 60 Hz cycle and compute the root-mean-square (RMS) value after subtracting the calibrated zero-current offset.
