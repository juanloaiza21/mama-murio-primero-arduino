// Arduino Uno EMULADO en tiempo real: ejecuta el firmware.elf REAL (el de `pio run`) en un
// ATmega328P de simavr a 16 MHz y deja manejar sus señales eléctricas mientras corre.
//
//   papa_avr ruta/firmware.elf
//
// stdin, una orden por línea (lo que en la instalación hacen el teléfono y los golpes):
//   hook <0|1>                 nivel del contacto del colgador en D2 (0 = cerrado a GND)
//   hit <canal 0-3> <mV> [ms]  pulso de tensión de un piezo en A0..A3 (por omisión 3 ms)
//   dial <0-9>                 marcar un dígito: N aperturas del contacto en D3 (0 = 10)
//   tx <texto>                 bytes que llegan por el USB (el texto más «\n»)
//   reset                      botón de reinicio (la EEPROM se conserva)
//   quit                       salir (también al cerrarse stdin)
//
// stdout: los bytes que el chip escribe por el puerto serie, sin tocar.
// stderr: «LED 0|1» (D13) y los errores.
//
// Emula el microcontrolador, no la electrónica: nada de ruido de piezos ni rebotes.

#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

#include "avr_adc.h"
#include "avr_ioport.h"
#include "avr_uart.h"
#include "sim_avr.h"
#include "sim_elf.h"

#define F_CPU_HZ 16000000UL
#define CYCLES_PER_MS (F_CPU_HZ / 1000UL)
#define MAX_EVENTS 4096
#define BOOT_MS 2.0      // antes de esto el setup() no ve lo que se fije en los pines
#define DIAL_OPEN_MS 60  // un disco real marca a ~10 pulsos por segundo: 60 ms abierto
#define DIAL_CLOSED_MS 40

typedef enum { EV_ADC, EV_PIN, EV_BYTE, EV_RESET } EvKind;
typedef struct { double t; EvKind kind; int a, b; unsigned long seq; } Event;

static Event pending[MAX_EVENTS];
static int n_pending = 0;
static unsigned long sequence = 0;

static avr_t* avr;
static int pin_level[2] = {1, 0};   // colgador suelto (pull-up) y disco cerrado
static int adc_mv[4] = {0, 0, 0, 0};
static avr_cycle_count_t cycle_base = 0;   // avr_reset() puede poner avr->cycle a 0
static double dial_free_at = 0.0, tx_free_at = 0.0;

// ---- órdenes que llegan por stdin (hilo aparte) -----------------------------
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static char queue[256][128];
static int q_head = 0, q_tail = 0;
static volatile int quitting = 0;

static void* reader(void* unused) {
  (void)unused;
  char line[128];
  while (!quitting && fgets(line, sizeof(line), stdin)) {
    line[strcspn(line, "\r\n")] = 0;
    pthread_mutex_lock(&lock);
    int next = (q_tail + 1) % 256;
    if (next != q_head) {
      memcpy(queue[q_tail], line, sizeof(line));
      q_tail = next;
    }
    pthread_mutex_unlock(&lock);
  }
  quitting = 1;
  return NULL;
}

// ---- emulación ---------------------------------------------------------------
static double now_ms(void) { return (double)(cycle_base + avr->cycle) / (double)CYCLES_PER_MS; }

static void on_uart_out(struct avr_irq_t* irq, uint32_t value, void* param) {
  (void)irq; (void)param;
  fputc((int)value, stdout);
  if (value == '\n') fflush(stdout);
}

static void on_led(struct avr_irq_t* irq, uint32_t value, void* param) {
  (void)irq; (void)param;
  fprintf(stderr, "LED %u\n", value ? 1u : 0u);
  fflush(stderr);
}

static avr_irq_t* pin_irq(int i) {
  return avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('D'), i == 0 ? 2 : 3);
}

static void drive_all(void) {   // tras arrancar o reiniciar: pasar antes por otro valor
  for (int i = 0; i < 2; ++i) {
    avr_raise_irq(pin_irq(i), !pin_level[i]);
    avr_raise_irq(pin_irq(i), pin_level[i]);
  }
  for (int i = 0; i < 4; ++i) {
    avr_irq_t* irq = avr_io_getirq(avr, AVR_IOCTL_ADC_GETIRQ, ADC_IRQ_ADC0 + i);
    avr_raise_irq(irq, adc_mv[i] + 1);
    avr_raise_irq(irq, adc_mv[i]);
  }
}

static void uart_setup(void) {
  uint32_t flags = 0;
  avr_ioctl(avr, AVR_IOCTL_UART_GET_FLAGS('0'), &flags);
  flags &= ~(AVR_UART_FLAG_STDIO | AVR_UART_FLAG_POLL_SLEEP);
  avr_ioctl(avr, AVR_IOCTL_UART_SET_FLAGS('0'), &flags);
}

static void schedule(double t, EvKind kind, int a, int b) {
  if (n_pending >= MAX_EVENTS) return;
  int i = n_pending;
  while (i > 0 && pending[i - 1].t > t) { pending[i] = pending[i - 1]; --i; }
  pending[i].t = t; pending[i].kind = kind; pending[i].a = a; pending[i].b = b;
  pending[i].seq = sequence++;
  ++n_pending;
}

static void command(const char* line) {
  const double t = now_ms() < BOOT_MS ? BOOT_MS : now_ms();
  int a, b, width;
  if (!strncmp(line, "tx ", 3)) {
    double tt = t > tx_free_at ? t : tx_free_at;
    for (const char* p = line + 3; *p; ++p, tt += 0.1) schedule(tt, EV_BYTE, (unsigned char)*p, 0);
    schedule(tt, EV_BYTE, '\n', 0);
    tx_free_at = tt + 0.1;
  } else if (sscanf(line, "hook %d", &a) == 1) {
    schedule(t, EV_PIN, 0, a ? 1 : 0);
  } else if (sscanf(line, "dial %d", &a) == 1 && a >= 0 && a <= 9) {
    double tt = t > dial_free_at ? t : dial_free_at;
    for (int i = 0; i < (a == 0 ? 10 : a); ++i) {
      schedule(tt, EV_PIN, 1, 1);
      schedule(tt + DIAL_OPEN_MS, EV_PIN, 1, 0);
      tt += DIAL_OPEN_MS + DIAL_CLOSED_MS;
    }
    dial_free_at = tt + 500;   // entre dígitos el disco vuelve a girar
  } else if (!strncmp(line, "hit ", 4)) {
    width = 3;
    if (sscanf(line + 4, "%d %d %d", &a, &b, &width) >= 2 && a >= 0 && a < 4) {
      schedule(t, EV_ADC, a, b);
      schedule(t + width, EV_ADC, a, 0);
    }
  } else if (!strcmp(line, "reset")) {
    schedule(t, EV_RESET, 0, 0);
  } else if (!strcmp(line, "quit")) {
    quitting = 1;
  }
}

static void run_until(double t_ms) {
  const avr_cycle_count_t target = (avr_cycle_count_t)(t_ms * (double)CYCLES_PER_MS);
  while (cycle_base + avr->cycle < target) {
    avr_run(avr);
    if (avr->state == cpu_Crashed || avr->state == cpu_Done || avr->state == cpu_Stopped) {
      fprintf(stderr, "CRASH estado=%d\n", avr->state);
      exit(3);
    }
  }
}

static void apply(const Event* e) {
  switch (e->kind) {
    case EV_ADC:
      adc_mv[e->a] = e->b;
      avr_raise_irq(avr_io_getirq(avr, AVR_IOCTL_ADC_GETIRQ, ADC_IRQ_ADC0 + e->a), e->b);
      break;
    case EV_PIN:
      pin_level[e->a] = e->b;
      avr_raise_irq(pin_irq(e->a), e->b);
      break;
    case EV_BYTE:
      avr_raise_irq(avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_INPUT), (uint32_t)e->a);
      break;
    case EV_RESET: {
      const avr_cycle_count_t before = avr->cycle;
      avr_reset(avr);
      cycle_base += before - avr->cycle;
      uart_setup();
      const double t = now_ms();
      run_until(t + BOOT_MS);
      drive_all();
      break;
    }
  }
}

static double wall_ms(void) {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}

int main(int argc, char** argv) {
  if (argc < 2) { fprintf(stderr, "uso: %s firmware.elf\n", argv[0]); return 2; }
#ifdef _WIN32
  _setmode(_fileno(stdout), _O_BINARY);
#endif
  elf_firmware_t fw;
  memset(&fw, 0, sizeof(fw));
  if (elf_read_firmware(argv[1], &fw) != 0) { fprintf(stderr, "no puedo leer %s\n", argv[1]); return 2; }
  strcpy(fw.mmcu, "atmega328p");
  fw.frequency = F_CPU_HZ;
  avr = avr_make_mcu_by_name("atmega328p");
  if (!avr) { fprintf(stderr, "simavr no conoce atmega328p\n"); return 2; }
  avr_init(avr);
  avr_load_firmware(avr, &fw);
  avr->frequency = F_CPU_HZ;
  avr->vcc = avr->avcc = avr->aref = 5000;   // mV
  avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_OUTPUT), on_uart_out, NULL);
  avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('B'), 5), on_led, NULL);
  uart_setup();

  // el estado inicial de los contactos (las órdenes «hook» que ya estén esperando) se aplica
  // justo después del arranque
  run_until(BOOT_MS);
  drive_all();

  pthread_t thread;
  pthread_create(&thread, NULL, reader, NULL);

  double wall_start = wall_ms() - now_ms();
  while (!quitting) {
    pthread_mutex_lock(&lock);
    while (q_head != q_tail) {
      command(queue[q_head]);
      q_head = (q_head + 1) % 256;
    }
    pthread_mutex_unlock(&lock);

    double target = wall_ms() - wall_start;
    if (target > now_ms() + 200) {             // el PC se atrasó: no correr a toda prisa
      wall_start += target - (now_ms() + 200);
      target = now_ms() + 200;
    }
    while (n_pending && pending[0].t <= target) {
      const Event e = pending[0];
      memmove(pending, pending + 1, (size_t)(--n_pending) * sizeof(Event));
      run_until(e.t);
      apply(&e);
    }
    run_until(target);
    struct timespec pause = {0, 1000000};      // 1 ms
    nanosleep(&pause, NULL);
  }
  fflush(stdout);
  return 0;
}
