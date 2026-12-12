// Arnés de simavr: ejecuta el firmware.elf REAL (el que compila `pio run`) en un
// ATmega328P emulado a 16 MHz y lo alimenta con señales eléctricas.
//
//   gcc -O1 -o simavr_harness simavr_harness.c -lsimavr -lelf
//   ./simavr_harness ruta/firmware.elf < escenario.txt
//
// Escenario (stdin), una acción por línea, tiempo en milisegundos de la placa:
//   <t_ms> adc <canal 0-3> <milivoltios>   tensión en A0..A3 (0 a 5000 mV)
//   <t_ms> pin <hook|dial> <0|1>           nivel que fuerza el contacto en D2 / D3
//   <t_ms> tx <texto>                      envía «texto\n» por el USB (115200 bps)
//   <t_ms> reset                           reinicia el micro (la EEPROM se conserva)
//   <t_ms> end                             hasta aquí corre la simulación
//
// Salida (stdout):
//   <t_ms> RX <línea>      lo que el firmware escribe por el puerto serie
//   <t_ms> LED <0|1>       cambios del LED de la placa (D13)
//
// Los contactos se modelan como los pone la placa: INPUT_PULLUP, así que
// «cerrado a GND» = 0 y «abierto» = 1. La EEPROM se conserva en `reset`.

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "avr_adc.h"
#include "avr_ioport.h"
#include "avr_uart.h"
#include "sim_avr.h"
#include "sim_elf.h"

#define F_CPU_HZ 16000000UL
#define CYCLES_PER_MS (F_CPU_HZ / 1000UL)
#define MAX_EVENTS 20000

typedef enum { EV_ADC, EV_PIN, EV_BYTE, EV_RESET, EV_END } EvKind;

typedef struct {
  double t_ms;
  EvKind kind;
  int a;  // canal / pin (0 = hook, 1 = dial) / byte
  int b;  // mV / nivel
  int seq;
} Event;

static Event events[MAX_EVENTS];
static int n_events = 0;

static avr_t* avr;
static char rx_line[256];
static int rx_len = 0;
static int pin_level[2] = {1, 0};   // hook suelto (pull-up) y disco cerrado
static int adc_mv[4] = {0, 0, 0, 0};

// Algunas versiones de simavr ponen avr->cycle a 0 en avr_reset(); cycle_base compensa eso
// para que el tiempo del escenario sea continuo con cualquier versión.
static avr_cycle_count_t cycle_base = 0;
static double now_ms(void) { return (double)(cycle_base + avr->cycle) / (double)CYCLES_PER_MS; }

static void on_uart_out(struct avr_irq_t* irq, uint32_t value, void* param) {
  (void)irq; (void)param;
  char c = (char)value;
  if (c == '\r') return;
  if (c == '\n') {
    rx_line[rx_len] = 0;
    printf("%.3f RX %s\n", now_ms(), rx_line);
    rx_len = 0;
  } else if (rx_len < (int)sizeof(rx_line) - 1) {
    rx_line[rx_len++] = c;
  }
}

static void on_led(struct avr_irq_t* irq, uint32_t value, void* param) {
  (void)irq; (void)param;
  printf("%.3f LED %u\n", now_ms(), value ? 1u : 0u);
}

// Simavr no notifica un irq si se levanta el mismo valor que ya tenía, y un reinicio
// borra los registros PIN pero no el valor del irq. Por eso, tras un reinicio hay
// que pasar antes por un valor distinto («force»).
static void drive_pins(int force) {
  for (int i = 0; i < 2; ++i) {
    avr_irq_t* irq = avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('D'), i == 0 ? 2 : 3);
    if (force) avr_raise_irq(irq, !pin_level[i]);
    avr_raise_irq(irq, pin_level[i]);
  }
}

static void drive_adc(int force) {
  for (int i = 0; i < 4; ++i) {
    avr_irq_t* irq = avr_io_getirq(avr, AVR_IOCTL_ADC_GETIRQ, ADC_IRQ_ADC0 + i);
    if (force) avr_raise_irq(irq, adc_mv[i] + 1);
    avr_raise_irq(irq, adc_mv[i]);
  }
}

static void uart_setup(void) {
  uint32_t flags = 0;
  avr_ioctl(avr, AVR_IOCTL_UART_GET_FLAGS('0'), &flags);
  flags &= ~(AVR_UART_FLAG_STDIO | AVR_UART_FLAG_POLL_SLEEP);
  avr_ioctl(avr, AVR_IOCTL_UART_SET_FLAGS('0'), &flags);
}

static void add_event(double t, EvKind k, int a, int b) {
  if (n_events >= MAX_EVENTS) { fprintf(stderr, "demasiados eventos\n"); exit(2); }
  events[n_events].t_ms = t; events[n_events].kind = k;
  events[n_events].a = a; events[n_events].b = b; events[n_events].seq = n_events;
  ++n_events;
}

static int cmp_events(const void* x, const void* y) {
  const Event* a = x; const Event* b = y;
  if (a->t_ms < b->t_ms) return -1;
  if (a->t_ms > b->t_ms) return 1;
  return a->seq - b->seq;  // estable
}

static void run_until(double t_ms) {
  const avr_cycle_count_t target = (avr_cycle_count_t)(t_ms * (double)CYCLES_PER_MS);
  while (cycle_base + avr->cycle < target) {
    avr_run(avr);
    if (avr->state == cpu_Crashed || avr->state == cpu_Done || avr->state == cpu_Stopped) {
      printf("%.3f CRASH estado=%d\n", now_ms(), avr->state);
      fflush(stdout);
      exit(3);
    }
  }
}

static void load_scenario(void) {
  char line[512];
  while (fgets(line, sizeof(line), stdin)) {
    double t; char action[32]; int off = 0;
    if (line[0] == '#' || line[0] == '\n') continue;
    if (sscanf(line, "%lf %31s %n", &t, action, &off) < 2) continue;
    char* rest = line + off;
    rest[strcspn(rest, "\r\n")] = 0;
    if (!strcmp(action, "adc")) {
      int ch, mv;
      if (sscanf(rest, "%d %d", &ch, &mv) == 2 && ch >= 0 && ch < 4) add_event(t, EV_ADC, ch, mv);
    } else if (!strcmp(action, "pin")) {
      char name[16]; int level;
      if (sscanf(rest, "%15s %d", name, &level) == 2)
        add_event(t, EV_PIN, !strcmp(name, "dial") ? 1 : 0, level ? 1 : 0);
    } else if (!strcmp(action, "tx")) {
      // un carácter cada 0,1 ms (≈ 115200 bps)
      double tt = t;
      for (const char* p = rest; *p; ++p, tt += 0.1) add_event(tt, EV_BYTE, (unsigned char)*p, 0);
      add_event(tt, EV_BYTE, '\n', 0);
    } else if (!strcmp(action, "reset")) {
      add_event(t, EV_RESET, 0, 0);
    } else if (!strcmp(action, "end")) {
      add_event(t, EV_END, 0, 0);
    }
  }
  qsort(events, n_events, sizeof(Event), cmp_events);
}

int main(int argc, char** argv) {
  if (argc < 2) { fprintf(stderr, "uso: %s firmware.elf < escenario\n", argv[0]); return 2; }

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

  load_scenario();
  double end_ms = 0;
  for (int i = 0; i < n_events; ++i) if (events[i].kind == EV_END && events[i].t_ms > end_ms) end_ms = events[i].t_ms;
  if (end_ms <= 0) { fprintf(stderr, "el escenario necesita una línea «<t> end»\n"); return 2; }

  // Observado: lo que se fija en un pin antes de que el programa termine su setup()
  // (≈ 0,3 ms) no llega al firmware. Por eso el estado inicial de los contactos y del ADC
  // se aplica a los 2 ms (READY sale a ≈ 0,8 ms) y ningún evento se adelanta a ese instante.
  const double kStartMs = 2.0;
  run_until(kStartMs);
  drive_pins(1);
  drive_adc(1);

  for (int i = 0; i < n_events; ++i) {
    const Event* e = &events[i];
    if (e->t_ms > end_ms) break;
    run_until(e->t_ms < kStartMs ? kStartMs : e->t_ms);
    switch (e->kind) {
      case EV_ADC:
        adc_mv[e->a] = e->b;
        avr_raise_irq(avr_io_getirq(avr, AVR_IOCTL_ADC_GETIRQ, ADC_IRQ_ADC0 + e->a), e->b);
        break;
      case EV_PIN:
        pin_level[e->a] = e->b;
        avr_raise_irq(avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('D'), e->a == 0 ? 2 : 3), e->b);
        break;
      case EV_BYTE:
        avr_raise_irq(avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_INPUT), (uint32_t)e->a);
        break;
      case EV_RESET:
        {
          const avr_cycle_count_t before = avr->cycle;
          avr_reset(avr);        // simavr conserva la EEPROM, igual que la placa real
          cycle_base += before - avr->cycle;
        }
        uart_setup();
        rx_len = 0;
        drive_pins(1);
        drive_adc(1);
        printf("%.3f RESET\n", now_ms());
        break;
      case EV_END:
        break;
    }
  }
  run_until(end_ms);
  fflush(stdout);
  avr_terminate(avr);
  return 0;
}
