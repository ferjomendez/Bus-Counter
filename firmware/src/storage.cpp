#include "storage.h"

#include <Arduino.h>
#include <Preferences.h>
#include <bootloader_random.h>
#include <esp_random.h>

static Preferences prefs;
static const char* NS = "counter";

void storageLoad(counter::Tally& t) {
  prefs.begin(NS, true);
  t.count = prefs.getInt("count", 0);
  t.in = prefs.getUInt("in", 0);
  t.out = prefs.getUInt("out", 0);
  t.seq = prefs.getUInt("seq", 0);
  t.epoch = prefs.getUInt("epoch", 0);
  prefs.end();

  // Memoria vacia (placa nueva o borrada): seq parte de cero y un epoch nuevo se lo avisa
  // al servidor. Se guarda de inmediato, antes de la primera publicacion. Va en una apertura
  // de escritura, porque la de solo lectura falla si el espacio aun no existe.
  if (t.epoch == 0) {
    // Sin WiFi encendido, esp_random() necesita esta fuente de ruido para ser aleatorio.
    // Solo se puede usar antes de iniciar el WiFi y el ADC, como aqui en setup().
    bootloader_random_enable();
    while (t.epoch == 0) t.epoch = esp_random();
    bootloader_random_disable();
    const bool saved = prefs.begin(NS, false) && prefs.putUInt("epoch", t.epoch) > 0;
    prefs.end();
    if (!saved) {
      Serial.println("[conteo] AVISO: no se pudo guardar el epoch en memoria. Al reiniciar se creara "
                     "otro y el servidor borrara los eventos de este bus.");
    }
  }
}

// Se guarda en cada paso: seq debe sobrevivir a un reinicio para que el servidor
// no descarte eventos nuevos como duplicados. NVS reparte el desgaste de la flash.
void storageSave(const counter::Tally& t) {
  prefs.begin(NS, false);
  prefs.putInt("count", t.count);
  prefs.putUInt("in", t.in);
  prefs.putUInt("out", t.out);
  prefs.putUInt("seq", t.seq);
  prefs.end();
}
