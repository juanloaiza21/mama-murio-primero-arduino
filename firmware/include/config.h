// Configuración de hardware y tiempos del firmware.
// Los pines salen de los planos eléctricos (docs/planos.pdf, E03 y E06) y ya se
// contrastaron. La polaridad del colgador NO la fija el plano: ver HOOK_UP_LEVEL.
// Resumen del contraste en docs/protocol.md §7.
#pragma once
#include <Arduino.h>

// ---- Comunicación -----------------------------------------------------------
#define SERIAL_BAUD 115200

// ---- Pines (planos E01 / E03) -----------------------------------------------
// Piezos PZ1 a PZ4: 1 MΩ a GND y zener de 5,1 V por canal.
static const uint8_t PIEZO_PINS[4] = {A0, A1, A2, A3};
#define PIN_HOOK 2   // S1, colgador, INPUT_PULLUP
#define PIN_DIAL 3   // S2, contacto de pulsos del disco, INPUT_PULLUP
#define PIN_LED LED_BUILTIN  // D13

// ---- Polaridades ------------------------------------------------------------
// Nivel de PIN_HOOK cuando el teléfono está DESCOLGADO.
//   LOW  = contacto cerrado a GND al descolgar.
//   HIGH = al revés.
// El plano no lo dice: la nota 3 de E03 es «si el colgador lee al revés, se cambia en el
// programa». *** COMPROBAR EN OBRA: con el auricular colgado debe llegar DOWN tras READY;
// si llega UP, cambia este valor. ***
#define HOOK_UP_LEVEL LOW

// Nivel de PIN_DIAL cuando el contacto de pulsos está ABIERTO (= un pulso).
// En reposo el contacto está cerrado (LOW); cada pulso lo abre (HIGH).
#define DIAL_OPEN_LEVEL HIGH

// ---- Tiempos ----------------------------------------------------------------
#define HOOK_DEBOUNCE_MS 50       // antirrebote del colgador
#define DIAL_DEBOUNCE_MS 5        // antirrebote del contacto de pulsos
#define DIAL_DIGIT_TIMEOUT_MS 300 // sin pulsos este tiempo = fin de dígito (N1/N2 sin cablear)
#define DIAL_MAX_OPEN_MS 200      // contacto abierto más que esto = falla, se descarta el dígito
#define HEARTBEAT_MS 1000         // periodo de HB
#define RAW_PERIOD_MS 20          // periodo de RAW (50 Hz)
#define LED_PULSE_MS 40           // cuánto se enciende el LED en cada golpe

// ---- Lectura de los piezos --------------------------------------------------
// 1 = antes de cada lectura útil se hace una de descarte en el mismo canal.
// La fuente (piezo con 1 MΩ a GND) tiene una impedancia mucho mayor que los
// ~10 kΩ que pide el ADC del Uno; sin la lectura de descarte, el canal anterior
// «se cuela» en el siguiente. Cuesta ~110 µs por canal: el loop sigue a ~1 kHz.
#define ADC_DUMMY_READ 1

// 1 = RAW envía el máximo de cada canal desde el mensaje anterior (no se pierden
// los golpes de 1 a 5 ms). 0 = envía la última lectura instantánea.
#define RAW_PEAK_HOLD 1

// ---- EEPROM -----------------------------------------------------------------
#define EEPROM_ADDR 0  // 10 bytes: ver settings.h
