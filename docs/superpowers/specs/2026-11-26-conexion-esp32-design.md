# Conectar la ESP32 real al Bus Counter (diseño corto)

Fecha: 2026-11-26. Estado: pendiente de aprobación.

## Para qué

La placa está armada y nunca ha usado el software del proyecto. Terminado significa que las
pasadas por la puerta se ven en el panel como bus `B01`.

Comprobado: dos sensores VL53L0X de 4 pines responden con A en SDA 21 / SCL 22 y B en
SDA 32 / SCL 33.

## Objetivos

1. El firmware funciona con ese cableado.
2. La placa se conecta por WiFi y MQTT con TLS al servidor en este PC.
3. Una placa que vuelve a numerar desde cero (nueva o con la memoria borrada) no ensucia el
   conteo.

**Fuera de alcance:** confirmación de comandos, hora de los eventos guardados sin conexión,
autenticación del panel (opción C).

**Sería un fracaso** que el panel muestre `B01` conectado pero con un conteo mezclado con los
datos del simulador.

## Enfoques

| Opción | Cambio | A cambio |
|---|---|---|
| A. Solo configurar | WiFi, IP, certificado, firewall, grabar | El error de numeración queda |
| **B. Configurar y corregir la numeración (elegida)** | A más el arreglo | Cambio acotado |
| C. B más endurecimiento | Confirmación de comandos y hora sin conexión | Mucho más trabajo, no hace falta para conectar |

Cómo detectar la numeración nueva (decisión propuesta):

- **Identificador `epoch` enviado por la placa (propuesto).** Exacto. Toca firmware, simulador y
  servidor.
- Adivinarlo solo en el servidor. Descartado: es normal que un conteo traiga un `seq` menor que
  el último evento recibido, así que habría falsos reinicios.

## Cambios

### 1. Sensores en dos buses I2C

- `config.example.h` y `config.h`: `PIN_SDA_A 21`, `PIN_SCL_A 22`, `PIN_SDA_B 32`,
  `PIN_SCL_B 33`. Se eliminan los pines XSHUT y las direcciones 0x30/0x31.
- `sensors.cpp`: sensor A en `Wire`, sensor B en `Wire1`, ambos en la dirección 0x29. Los
  mensajes de error nombran los pines del sensor que falló.
- `firmware/README.md`: tabla de cableado nueva.

### 2. Numeración (`epoch`)

- Firmware: número aleatorio de 32 bits distinto de cero, creado cuando la memoria (NVS) no lo
  tiene y guardado junto al contador. Se envía como `epoch` en `event` y `count`.
- Simulador: igual, guardado en `state.json` y renovado con `--reset-state`.
- Servidor: columna `epoch` en `buses`, agregada también a bases ya existentes. Si un `event` o
  `count` trae un `epoch` distinto del guardado (incluido "sin guardar"), borra los eventos de
  ese bus, reinicia su conteo y secuencia, y guarda el nuevo. Los gráficos (`count_samples`), el
  nombre, el tipo y el recorrido se conservan.
- Mensajes sin `epoch` se procesan como hoy.
- Tests nuevos, escritos antes del código: placa nueva sobre datos antiguos, primer mensaje
  `count` o `event`, duplicado dentro del mismo `epoch`, base antigua sin la columna.

### 3. Puesta en marcha

| Paso | Quién |
|---|---|
| Confirmar una red WiFi de 2,4 GHz con internet, en la misma red local que el PC | Tú |
| Fijar `ADVERTISED_IP` en `.env` (hoy el PC es 192.168.1.83; conviene reservarla en el router) | Yo |
| Escribir nombre y clave del WiFi en `firmware/include/config.h` | Tú |
| Respaldar la base de datos y empezar con una vacía | Yo |
| Regenerar el certificado (`manage.py certs --force`) | Yo |
| Abrir el firewall (`setup.ps1 -Firewall`, pide permiso de administrador) | Tú apruebas |
| Grabar la placa (`manage.py flash --monitor`) con el USB conectado | Yo, con la placa enchufada |
| Montar los sensores (10 a 15 cm entre sí) y calibrar en `/debug` | Tú, yo ajusto valores |

## Listo cuando

- Pasan los tests del servidor, simulador y broker, y el firmware compila.
- El monitor serie muestra los sensores OK y la conexión MQTT.
- El panel muestra `B01` conectado; pasar hacia adentro suma 1 y hacia afuera resta 1.
- Tras desenchufar y enchufar la placa, el conteo se mantiene.

## A criterio de quien implemente

Nombres internos, forma de la migración y textos de los mensajes.
