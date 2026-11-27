# Conexión de la ESP32 real: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que la ESP32 armada cuente pasadas y se vean en el panel como bus `B01`.

**Architecture:** El firmware lee cada VL53L0X en su propio bus I2C. La placa y el simulador envían un `epoch` en `event` y `count`; cuando cambia, el servidor descarta los eventos anteriores de ese bus. Al final se configura la red, el certificado y la base en este PC.

**Tech Stack:** PlatformIO + Arduino (ESP32), Adafruit_VL53L0X, Python 3.11, SQLite, paho-mqtt, pytest, Mosquitto.

**Spec:** `docs/superpowers/specs/2026-11-26-conexion-esp32-design.md`

## Global Constraints

- Sensor A: SDA 21, SCL 22 (`Wire`). Sensor B: SDA 32, SCL 33 (`Wire1`). Ambos en 0x29, sin XSHUT.
- `epoch`: entero de 32 bits distinto de cero, en `event` y `count`. `status` y `cmd` no cambian.
- Mensajes sin `epoch` se procesan como hoy.
- Al cambiar el `epoch` se conservan `count_samples`, nombre, tipo y recorrido.
- No imprimir ni escribir en el chat claves de `.env`, `config.h` o `secrets.h`.
- No hacer commits salvo que el usuario lo pida (y entonces en una rama, no en `main`).
- Comandos desde la raíz del proyecto, con `.\.venv\Scripts\python.exe`.

## Review Focus

1. Reinicio del servidor: el `count` retenido con el mismo `epoch` no borra nada (Tarea 2).
2. El `count` retenido de una placa recién borrada, recibido con el servidor atrasado, sí reinicia el bus (Tarea 2).
3. `epoch` inválido (texto, booleano, 0, negativo) se trata como ausente, sin borrar eventos (Tarea 2).
4. Reiniciar un bus no toca los eventos de otro (Tarea 2).
5. `manage.py start --sim` con la placa real encendida alternaría dos `epoch` en `B01` y borraría eventos en cada cambio: queda advertido en `README.md` (Tarea 3).

---

### Task 1: Sensores en dos buses I2C

**Files:**
- Modify: `firmware/include/config.example.h:63-70`
- Modify: `firmware/include/config.h` (local, ignorado por git; cambiar solo el bloque de pines, sin tocar el WiFi)
- Modify: `firmware/src/sensors.cpp`
- Modify: `firmware/README.md` (sección Cableado)

**Interfaces:**
- Produces: macros `PIN_SDA_A 21`, `PIN_SCL_A 22`, `PIN_SDA_B 32`, `PIN_SCL_B 33`. Se eliminan `PIN_SDA`, `PIN_SCL`, `PIN_XSHUT_A`, `PIN_XSHUT_B`, `ADDR_A`, `ADDR_B`. La interfaz de `sensors.h` no cambia.

No hay prueba automática posible sin hardware: la verifica la compilación y, en la Tarea 4, el monitor serie.

- [ ] **Step 1:** Reemplazar el bloque de pines en `config.example.h` y `config.h`.
- [ ] **Step 2:** En `sensors.cpp`, `sensorsBegin()` inicia `Wire.begin(PIN_SDA_A, PIN_SCL_A)` y `Wire1.begin(PIN_SDA_B, PIN_SCL_B)` antes de crear la tarea. `initSensors()` llama `begin(0x29, false, &Wire, VL53L0X_SENSE_LONG_RANGE)` para A y lo mismo con `&Wire1` para B, sin XSHUT. Mensajes de error: `No responde el sensor A. Revisa VIN, GND, SDA (GPIO 21) y SCL (GPIO 22).` y el equivalente de B con 32 y 33.
- [ ] **Step 3:** Actualizar la tabla de cableado del README del firmware (una columna por sensor, sin XSHUT ni direcciones 0x30/0x31) y la mención de placas "GY-530" para incluir módulos de 4 pines.
- [ ] **Step 4:** Run: `.\.venv\Scripts\python.exe manage.py flash --build-only`. Expected: `SUCCESS`.
- [ ] **Step 5:** `grep -rn "XSHUT\|ADDR_A\|ADDR_B" firmware --exclude-dir=.pio` no devuelve nada.

### Task 2: El servidor reinicia un bus cuando cambia su `epoch`

**Files:**
- Modify: `server/app/db.py`
- Modify: `server/app/service.py` (`_on_event`, `_on_count`)
- Test: `server/tests/test_service.py`

**Interfaces:**
- Consumes: payloads `event` y `count` con clave opcional `epoch`.
- Produces: columna `buses.epoch INTEGER` (nula por defecto); `BusService._check_epoch(self, bus_id: str, epoch: object) -> None`, llamado después de `_ensure_bus` y de validar el resto del mensaje, antes de insertar o reconstruir.

- [ ] **Step 1: Escribir las pruebas que fallan**

```python
def ev(svc, seq, epoch, bus="B01", direction="in", retained=False):
    return send(svc, bus, "event", retained=retained, seq=seq, dir=direction, up_ms=seq, epoch=epoch)


def snap(svc, seq, count, epoch, retained=False):
    return send(svc, "B01", "count", retained=retained, seq=seq, count=count,
                epoch=epoch, **{"in": count, "out": 0})


def test_placa_nueva_sobre_datos_antiguos_por_count(svc):
    for s in (1, 2, 3):
        event(svc, "B01", s)                 # simulador, sin epoch
    snap(svc, 0, 0, epoch=7)
    bus = svc.get_bus("B01")
    assert bus["count"] == 0 and bus["last_seq"] == 0 and svc.events("B01") == []


def test_placa_nueva_sobre_datos_antiguos_por_event(svc):
    for s in (1, 2, 3):
        event(svc, "B01", s)
    ev(svc, 1, epoch=7)
    bus = svc.get_bus("B01")
    assert bus["count"] == 1 and not bus["incomplete"] and len(svc.events("B01")) == 1


def test_cambio_entre_dos_epoch(svc):
    ev(svc, 1, epoch=7)
    ev(svc, 2, epoch=7)
    ev(svc, 1, epoch=8, direction="in")
    assert svc.get_bus("B01")["count"] == 1 and len(svc.events("B01")) == 1


def test_mismo_epoch_deduplica_y_count_retenido_no_borra(svc):
    ev(svc, 1, epoch=7)
    ev(svc, 1, epoch=7)
    ev(svc, 2, epoch=7)
    snap(svc, 1, 1, epoch=7, retained=True)
    assert svc.get_bus("B01")["count"] == 2 and len(svc.events("B01")) == 2


def test_count_retenido_de_epoch_nuevo_reinicia(svc):
    ev(svc, 1, epoch=7)
    snap(svc, 0, 0, epoch=8, retained=True)
    bus = svc.get_bus("B01")
    assert bus["count"] == 0 and svc.events("B01") == []


@pytest.mark.parametrize("bad", ["7", True, 0, -1, None])
def test_epoch_invalido_se_ignora(svc, bad):
    ev(svc, 1, epoch=7)
    ev(svc, 2, epoch=bad)
    assert len(svc.events("B01")) == 2


def test_reinicio_no_toca_otro_bus_ni_las_muestras(svc, clock):
    ev(svc, 1, epoch=7)
    ev(svc, 1, epoch=5, bus="B02")
    svc.sample_counts()
    before = len(svc.history("B01", clock.t - 3600, clock.t))
    ev(svc, 1, epoch=8)
    assert len(svc.events("B02")) == 1
    assert len(svc.history("B01", clock.t - 3600, clock.t)) == before


def test_base_antigua_gana_la_columna_epoch(tmp_path):
    path = tmp_path / "vieja.db"
    conn = db.connect(path)
    conn.execute("ALTER TABLE buses DROP COLUMN epoch")
    conn.close()
    svc = BusService(db.connect(path))
    ev(svc, 1, epoch=7)
    assert svc.get_bus("B01")["count"] == 1
```

- [ ] **Step 2:** Run: `.\.venv\Scripts\python.exe -m pytest server/tests/test_service.py -q`. Expected: fallan las pruebas nuevas que dependen del reinicio y la de la columna.
- [ ] **Step 3:** En `db.py`, agregar `epoch INTEGER` a `buses` en `SCHEMA` y, en `connect`, hacer `ALTER TABLE buses ADD COLUMN epoch INTEGER` si `PRAGMA table_info(buses)` no la tiene.
- [ ] **Step 4:** En `service.py`, implementar `_check_epoch`: válido solo si `_is_int(epoch) and epoch > 0`; si difiere del guardado (nulo incluido), borrar `events` del bus, dejar `count`, `in_total`, `out_total`, `incomplete` en 0, `last_seq` y `snapshot_seq` en `NULL`, guardar el `epoch` y registrar un `log.info`.
- [ ] **Step 5:** Run: el mismo comando. Expected: todo pasa.

### Task 3: La placa y el simulador envían `epoch`

**Files:**
- Modify: `firmware/lib/counter/counter.h` (`Tally`), `firmware/src/storage.cpp`, `firmware/src/net.cpp:55-77`
- Modify: `simulator/sim.py`
- Modify: `firmware/README.md` (Qué guarda el equipo), `README.md` (advertencia del simulador)
- Test: `simulator/tests/test_sim.py`

**Interfaces:**
- Consumes: reglas de `epoch` de la Tarea 2.
- Produces: `uint32_t counter::Tally::epoch = 0`; en el simulador `SimBus.epoch: int` y `new_epoch() -> int` (entre 1 y 2**32 - 1).

- [ ] **Step 1: Escribir la prueba del simulador que falla**

```python
def test_epoch_va_en_eventos_y_se_guarda(tmp_path, monkeypatch):
    monkeypatch.setattr(sim, "STATE_FILE", tmp_path / "state.json")
    b = sim.SimBus("B01", "x", "big", "UAI-Grecia", "normal", 50, {}, epoch=7)
    b.passenger("in")                        # sin conexion: queda en cola
    assert b.pending[0]["epoch"] == 7
    sim.save_state([b])
    assert sim.load_state()["B01"]["epoch"] == 7
    assert 1 <= sim.new_epoch() <= 2**32 - 1
```

Ajustar el `import` al estilo que ya usa `test_sim.py`.

- [ ] **Step 2:** Run: `.\.venv\Scripts\python.exe -m pytest simulator/tests -q`. Expected: FAIL.
- [ ] **Step 3:** En `sim.py`: `epoch` en `SimBus` (por defecto `new_epoch()` con `field(default_factory=...)`), incluido en `event`, `count` y `state.json`; al cargar estado se usa `s.get("epoch")` y, si falta, queda el nuevo. `--reset-state` genera uno nuevo porque no carga estado. `new_epoch` usa `secrets`, no `random`, para que `--seed` no lo repita.
- [ ] **Step 4:** Run: el mismo comando. Expected: PASS.
- [ ] **Step 5:** En el firmware: `storageLoad` lee la clave `epoch` de NVS; si es 0, genera con `esp_random()` hasta que no sea 0 y la guarda. Ojo: `prefs.begin(NS, true)` falla en una placa sin el espacio creado, así que la escritura va en una apertura de lectura y escritura. `publishCount` y `flushEvents` agregan `"epoch":%lu` y sus buffers pasan a 160 y 144 bytes.
- [ ] **Step 6:** Run: `.\.venv\Scripts\python.exe manage.py flash --build-only` y `.\.venv\Scripts\python.exe manage.py test`. Expected: `SUCCESS` y todas las pruebas pasan. Correr `manage.py test --firmware` solo si hay `g++`; si no, decirlo.
- [ ] **Step 7:** Documentar en ambos README: el `epoch` y no usar `--sim` con un ID que use una placa real.

### Task 4: Puesta en marcha en este PC

**Files:**
- Modify: `.env` (solo `ADVERTISED_IP`)
- Mover: `server/data/bus_counter.db*` a `server/data/respaldo-2026-11-26/`

- [ ] **Step 1:** Comprobar la IP Wi-Fi actual y escribirla en `ADVERTISED_IP` (al planificar: `192.168.1.83`).
- [ ] **Step 2:** Comprobar que nada escucha en 8000 ni 8883. Mover juntos la base, sus archivos `-wal` y `-shm`, y `broker/data/mosquitto.db` (guarda mensajes retenidos del simulador) al respaldo; verificar que no quede ninguno. No borrar nada.
- [ ] **Step 3:** Run: `.\.venv\Scripts\python.exe manage.py certs --force`. Expected: el SAN de `server.crt` incluye la IP del paso 1.
- [ ] **Step 4 (usuario):** `powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Firewall`, aprobando el permiso de administrador.
- [ ] **Step 5 (usuario):** WiFi de 2,4 GHz en `config.h` y placa enchufada por USB.
- [ ] **Step 6:** En el panel de terminal del usuario (ambos quedan corriendo): `.\.venv\Scripts\python.exe manage.py start` (sin `--sim`) y, en otra pestaña, `.\.venv\Scripts\python.exe manage.py flash --monitor --port COM3` (confirmar el puerto; COM6 y COM7 son Bluetooth). Con el monitor abierto, pulsar EN. Expected: `[sensores] OK`, `[mqtt] Conectado a`. Pulsar EN 3 veces más: nunca `No responde`. Cerrar el monitor antes de volver a grabar.
- [ ] **Step 7:** El panel muestra `B01` conectado; adentro suma 1, afuera resta 1; tras desenchufar y enchufar se mantiene el conteo.
- [ ] **Step 8 (usuario):** Montar los sensores a 10 a 15 cm y calibrar en `http://192.168.4.1/debug`; ajustar `MARGEN_MM` y `DEBOUNCE_MS` y volver a grabar.
