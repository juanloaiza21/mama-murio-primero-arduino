// Lee bytes de stdin, los pasa por el LineBuffer y el CommandHandler REALES del
// firmware e imprime cada respuesta. Sirve para comprobar que el simulador en
// Python contesta igual que el firmware (test_conformance.py).
#include <stdio.h>
#include <string.h>
#include "command_parser.h"

int main() {
  papa::Settings settings = papa::kDefaultSettings;
  papa::CommandHandler handler(&settings);
  papa::LineBuffer lb;
  char reply[64];
  int c;
  while ((c = getchar()) != EOF) {
    const papa::LineStatus st = lb.push(static_cast<char>(c));
    if (st == papa::LineStatus::kNone) continue;
    if (st == papa::LineStatus::kOverflow) {
      fputs("ERR,SYNTAX\n", stdout);
      continue;
    }
    handler.handle(lb.line(), reply, sizeof reply);
    if (reply[0] != '\0') fputs(reply, stdout);
  }
  return 0;
}
