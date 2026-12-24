#include <NimBLEDevice.h>
#include <NimBLEHIDDevice.h>
#include <Preferences.h>
#include <esp_sleep.h>
#include <esp_pm.h>
#include <driver/gpio.h>
#include <soc/gpio_reg.h>

// ESP32-C3 / NimBLE-Arduino 2.x. GPIO 5 is the ONLY deep-sleep wake button.
const char *FIRMWARE_VERSION = "2.1.0";
const uint8_t buttonPins[] = {0, 1, 2, 3, 4, 20, 5, 8};
const uint8_t encA[] = {6, 9};
const uint8_t encB[] = {7, 10};
const char *SERVICE_UUID = "7c3a0001-8f6e-4d4b-a8f3-6f8f9c1b0001";
const char *EVENT_UUID = "7c3a0002-8f6e-4d4b-a8f3-6f8f9c1b0001";
const char *CONTROL_UUID = "7c3a0003-8f6e-4d4b-a8f3-6f8f9c1b0001";
constexpr uint32_t RELEASE_DEBOUNCE_MS = 10, REPEAT_DELAY = 400, REPEAT_RATE = 80;
constexpr uint32_t USB_TIMEOUT = 3000;
constexpr uint32_t APP_LEASE_MS = 45000; // In HID mode the app repeats KB MODE 1 every 20 s.
constexpr uint32_t SEND_TIMEOUT_MS = 2000;
constexpr int KEY_COUNT = 12;

struct Button {
  bool raw = HIGH, stable = HIGH;
  uint32_t changed = 0, pressed = 0, repeated = 0;
};
Button buttons[8];
bool suppressWakeClick = false;
uint32_t lastActivity = 0, lastHeartbeat = 0;
bool usbActive = false, idleMode = false, sleepEnabled = true;
bool usbEdges = false; // The app asked for DOWN/UP instead of PRESSED.
uint32_t idleMs = 60000, sleepMs = 600000;
String serialLine, usbSession;
Preferences preferences;
NimBLEServer *bleServer = nullptr;
NimBLECharacteristic *events = nullptr, *keyboardReport = nullptr, *consumerReport = nullptr;
volatile bool bleConnected = false, bleEdges = false, clearOutgoing = false;
volatile bool restartAdvertising = false, updateParams = false;
volatile uint16_t connectionHandle = BLE_HS_CONN_HANDLE_NONE;

// Standalone keyboard mode: used only while the desktop app is not in control.
bool hidEnabled = false;
volatile uint16_t hidHandle = BLE_HS_CONN_HANDLE_NONE;
volatile uint16_t appHandle = BLE_HS_CONN_HANDLE_NONE;
uint32_t appSeen = 0;
uint16_t heldKeys = 0;

// type 0 = none, 1 = keyboard (modifiers << 8 | usage), 2 = consumer usage.
// Order: buttons 1-6, then left / right / click for each encoder.
struct KeyMapping { uint8_t type; uint16_t code; };
KeyMapping keyMap[KEY_COUNT] = {};

const uint8_t REPORT_MAP[] = {
  0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x85, 0x01, // Keyboard, report 1
  0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7, 0x15, 0x00, 0x25, 0x01,
  0x75, 0x01, 0x95, 0x08, 0x81, 0x02,             // Modifiers
  0x75, 0x08, 0x95, 0x01, 0x81, 0x01,             // Reserved
  0x19, 0x00, 0x29, 0xFF, 0x15, 0x00, 0x26, 0xFF, 0x00,
  0x75, 0x08, 0x95, 0x06, 0x81, 0x00, 0xC0,       // Six keys
  0x05, 0x0C, 0x09, 0x01, 0xA1, 0x01, 0x85, 0x02, // Consumer control, report 2
  0x19, 0x00, 0x2A, 0xFF, 0x03, 0x15, 0x00, 0x26, 0xFF, 0x03,
  0x75, 0x10, 0x95, 0x01, 0x81, 0x00, 0xC0,
};

// BLE callbacks run on another task. Transfer configuration through a bounded queue.
struct ControlMessage { uint16_t handle; char text[80]; };
QueueHandle_t controls;

// Outgoing BLE data, touched only by loop(). Failed sends stay queued and are retried.
enum OutgoingKind : uint8_t { TEXT_EVENT, KEYBOARD_REPORT, CONSUMER_REPORT };
struct Outgoing { OutgoingKind kind; uint8_t length; uint8_t data[24]; uint32_t queued; };
constexpr int OUTGOING_SIZE = 48, OUTGOING_RESERVED = 16;
Outgoing outgoing[OUTGOING_SIZE];
int outgoingHead = 0, outgoingCount = 0;

struct Encoder {
  uint8_t state;
  int8_t steps;
  volatile int16_t pending; // negative = left, positive = right
};
Encoder encoders[2] = {};
portMUX_TYPE encoderLock = portMUX_INITIALIZER_UNLOCKED;
// Indexed by previous AB << 2 | current AB. Contact bounce cancels itself out.
const DRAM_ATTR int8_t QUADRATURE[16] = {0, 1, -1, 0, -1, 0, 0, 1, 1, 0, 0, -1, 0, -1, 1, 0};

uint8_t IRAM_ATTR readEncoder(int index) {
  uint32_t levels = REG_READ(GPIO_IN_REG);
  static const DRAM_ATTR uint8_t a[] = {6, 9}, b[] = {7, 10};
  return ((levels >> a[index]) & 1) << 1 | ((levels >> b[index]) & 1);
}

void IRAM_ATTR onEncoderChange(void *argument) {
  int index = (int)(intptr_t)argument;
  portENTER_CRITICAL_ISR(&encoderLock);
  Encoder &encoder = encoders[index];
  uint8_t state = readEncoder(index);
  encoder.steps += QUADRATURE[encoder.state << 2 | state];
  encoder.state = state;
  // One event per half cycle, as in earlier firmware; both pins agree at that point.
  if (state == 0 || state == 3) {
    if (encoder.steps >= 2) encoder.pending = encoder.pending + 1;
    else if (encoder.steps <= -2) encoder.pending = encoder.pending - 1;
    encoder.steps = 0;
  }
  portEXIT_CRITICAL_ISR(&encoderLock);
}

class ServerCallbacks : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer *, NimBLEConnInfo &info) override {
    connectionHandle = info.getConnHandle();
    if (!hidEnabled) bleEdges = false;
    bleConnected = true;
    updateParams = true;
    // A paired host holds its link open, so stay visible to the desktop app.
    if (hidEnabled) restartAdvertising = true;
  }
  void onDisconnect(NimBLEServer *server, NimBLEConnInfo &info, int) override {
    uint16_t handle = info.getConnHandle();
    uint16_t remaining = BLE_HS_CONN_HANDLE_NONE, encrypted = BLE_HS_CONN_HANDLE_NONE;
    for (uint16_t peer : server->getPeerDevices()) {
      if (peer == handle) continue;
      remaining = peer;
      if (server->getPeerInfoByHandle(peer).isEncrypted()) encrypted = peer;
    }
    if (appHandle == handle) {
      appHandle = BLE_HS_CONN_HANDLE_NONE;
      bleEdges = false;
    }
    if (hidHandle == handle) hidHandle = encrypted;
    connectionHandle = remaining;
    bleConnected = remaining != BLE_HS_CONN_HANDLE_NONE;
    if (!bleConnected) {
      bleEdges = false;
      clearOutgoing = true;
    }
    restartAdvertising = true;
  }
  void onAuthenticationComplete(NimBLEConnInfo &info) override {
    if (info.isEncrypted()) hidHandle = info.getConnHandle();
  }
};

class ControlCallbacks : public NimBLECharacteristicCallbacks {
  void onWrite(NimBLECharacteristic *characteristic, NimBLEConnInfo &info) override {
    auto value = characteristic->getValue();
    if (value.size() >= sizeof(ControlMessage::text)) return;
    ControlMessage message = {};
    message.handle = info.getConnHandle();
    memcpy(message.text, value.c_str(), value.size());
    xQueueSend(controls, &message, 0);
  }
};

uint16_t appTarget() {
  return hidEnabled ? appHandle : connectionHandle;
}

bool appActive() {
  return usbActive || appTarget() != BLE_HS_CONN_HANDLE_NONE;
}

bool edgesRequested() {
  return usbActive ? usbEdges : bleEdges;
}

void queueOutgoing(OutgoingKind kind, const void *data, size_t length, bool droppable = false) {
  // Rotation may be dropped under congestion; releases must not be, or keys stick.
  int limit = droppable ? OUTGOING_SIZE - OUTGOING_RESERVED : OUTGOING_SIZE;
  if (outgoingCount >= limit || length > sizeof(Outgoing::data)) return;
  Outgoing &item = outgoing[(outgoingHead + outgoingCount) % OUTGOING_SIZE];
  item.kind = kind;
  item.length = length;
  item.queued = millis();
  memcpy(item.data, data, length);
  ++outgoingCount;
}

void flushOutgoing() {
  if (clearOutgoing) {
    clearOutgoing = false;
    outgoingCount = 0;
    heldKeys = 0;
  }
  while (outgoingCount > 0) {
    Outgoing &item = outgoing[outgoingHead];
    auto characteristic = item.kind == TEXT_EVENT ? events
                          : item.kind == KEYBOARD_REPORT ? keyboardReport : consumerReport;
    uint16_t target = item.kind == TEXT_EVENT ? appTarget() : hidHandle;
    if (characteristic && target != BLE_HS_CONN_HANDLE_NONE) {
      characteristic->setValue(item.data, item.length);
      if (!characteristic->notify(item.data, item.length, target) &&
          millis() - item.queued < SEND_TIMEOUT_MS) return;
    }
    outgoingHead = (outgoingHead + 1) % OUTGOING_SIZE;
    --outgoingCount;
  }
}

void sendEvent(const char *text, bool droppable = false) {
  if (usbActive) Serial.println(text);
  else if (bleConnected) queueOutgoing(TEXT_EVENT, text, strlen(text), droppable);
}

void sendKeyReports(uint8_t type) {
  if (type == 1) {
    uint8_t report[8] = {};
    int used = 2;
    for (int i = 0; i < KEY_COUNT; ++i) {
      if (!(heldKeys & (1 << i)) || keyMap[i].type != 1) continue;
      report[0] |= keyMap[i].code >> 8;
      uint8_t usage = keyMap[i].code & 0xFF;
      if (usage && used < 8) report[used++] = usage;
    }
    queueOutgoing(KEYBOARD_REPORT, report, sizeof(report));
  } else if (type == 2) {
    uint16_t usage = 0;
    for (int i = 0; i < KEY_COUNT; ++i) {
      if ((heldKeys & (1 << i)) && keyMap[i].type == 2) usage = keyMap[i].code;
    }
    queueOutgoing(CONSUMER_REPORT, &usage, sizeof(usage));
  }
}

void setKey(int index, bool down) {
  uint16_t bit = 1 << index;
  if (hidHandle == BLE_HS_CONN_HANDLE_NONE) {
    heldKeys &= ~bit; // Forget keys whose host left while they were held.
    return;
  }
  if (bool(heldKeys & bit) == down) return;
  heldKeys = down ? heldKeys | bit : heldKeys & ~bit;
  sendKeyReports(keyMap[index].type);
}

void releaseKeys() {
  if (!heldKeys) return;
  heldKeys = 0;
  sendKeyReports(1);
  sendKeyReports(2);
}

void setPowerConfig(const String &command) {
  unsigned int enabled, idleSeconds, sleepSeconds;
  char extra;
  if (sscanf(command.c_str(), "KB POWER %u %u %u %c", &enabled, &idleSeconds,
             &sleepSeconds, &extra) != 3) return;
  if (enabled > 1 || idleSeconds < 10 || idleSeconds > 3600 ||
      sleepSeconds <= idleSeconds || sleepSeconds > 86400) return;
  bool changed = sleepEnabled != bool(enabled) || idleMs != idleSeconds * 1000UL ||
                 sleepMs != sleepSeconds * 1000UL;
  sleepEnabled = enabled;
  idleMs = idleSeconds * 1000UL;
  sleepMs = sleepSeconds * 1000UL;
  if (changed) {
    preferences.putBool("enabled", sleepEnabled);
    preferences.putUInt("idle", idleMs);
    preferences.putUInt("sleep", sleepMs);
  }
}

void sendInfo() {
  char info[24];
  snprintf(info, sizeof(info), "KB INFO %s %d", FIRMWARE_VERSION, hidEnabled);
  sendEvent(info);
}

void setKeyMap(const char *hex) {
  // Five hex digits per input: type, then a 16-bit code.
  if (strlen(hex) != KEY_COUNT * 5) return;
  KeyMapping parsed[KEY_COUNT] = {};
  for (int i = 0; i < KEY_COUNT; ++i) {
    char field[6] = {};
    memcpy(field, hex + i * 5, 5);
    for (char c : String(field)) if (!isxdigit(c)) return;
    uint32_t value = strtoul(field, nullptr, 16);
    parsed[i].type = value >> 16;
    parsed[i].code = value & 0xFFFF;
    if (parsed[i].type > 2) return;
  }
  bool changed = false;
  for (int i = 0; i < KEY_COUNT; ++i) {
    changed |= parsed[i].type != keyMap[i].type || parsed[i].code != keyMap[i].code;
  }
  if (!changed) return;
  releaseKeys();
  memcpy(keyMap, parsed, sizeof(keyMap));
  preferences.putString("keys", hex);
}

void restartDevice() {
  Serial.flush();
  delay(100);
  ESP.restart();
}

// USB only: anyone in radio range can write to the BLE control characteristic, and
// these commands decide what gets typed on a paired computer.
void handleUsbOnlyCommand(const String &command) {
  if (command == "KB HID 0" || command == "KB HID 1") {
    bool enabled = command.endsWith("1");
    if (enabled == hidEnabled) return;
    preferences.putBool("hid", enabled);
    restartDevice(); // GATT services are fixed once the BLE server has started.
  } else if (command.startsWith("KB KEYS ")) {
    setKeyMap(command.c_str() + 8);
  } else if (command == "KB UNPAIR") {
    NimBLEDevice::deleteAllBonds();
    restartDevice();
  }
}

void handleSerial() {
  // Limit work per pass so malformed traffic cannot starve physical input.
  for (int i = 0; i < 128 && Serial.available(); ++i) {
    char c = Serial.read();
    if (c == '\n') {
      serialLine.trim();
      if (serialLine.startsWith("KB HELLO ") && serialLine.length() <= 50) {
        usbSession = serialLine.substring(9);
        if (!usbSession.isEmpty()) {
          releaseKeys();
          usbActive = true;
          usbEdges = false;
          lastHeartbeat = millis();
          Serial.println("KB READY " + usbSession);
        }
      } else if (usbActive && serialLine == "KB PING " + usbSession) {
        lastHeartbeat = millis();
        Serial.println("KB PONG " + usbSession);
      } else if (usbActive && serialLine == "KB BYE " + usbSession) {
        usbActive = false;
        lastActivity = millis();
      } else if (usbActive && serialLine.startsWith("KB POWER ")) {
        setPowerConfig(serialLine);
      } else if (usbActive && serialLine == "KB MODE 1") {
        usbEdges = true;
        sendInfo();
      } else if (usbActive) {
        handleUsbOnlyCommand(serialLine);
      }
      serialLine = "";
    } else if (c != '\r') {
      if (serialLine.length() < 79) serialLine += c;
      else serialLine = "";
    }
  }
  if (usbActive && millis() - lastHeartbeat >= USB_TIMEOUT) {
    usbActive = false;
    // Allow a full reconnect window after cable removal.
    lastActivity = millis();
  }
}

void releaseApp() {
  appHandle = BLE_HS_CONN_HANDLE_NONE;
  bleEdges = false;
}

void handleControl() {
  ControlMessage message;
  while (xQueueReceive(controls, &message, 0) == pdTRUE) {
    if (strcmp(message.text, "KB MODE 1") == 0) {
      releaseKeys();
      flushOutgoing();
      appHandle = message.handle;
      appSeen = millis();
      bleEdges = true;
      if (!usbActive) sendInfo();
    } else if (strcmp(message.text, "KB BYE") == 0) {
      if (appHandle == message.handle) releaseApp();
    } else {
      setPowerConfig(String(message.text));
    }
  }
  // Windows keeps a paired link open after the app exits or crashes.
  if (hidEnabled && appHandle != BLE_HS_CONN_HANDLE_NONE && millis() - appSeen >= APP_LEASE_MS) {
    releaseApp();
  }
}

void setupHid() {
  auto hid = new NimBLEHIDDevice(bleServer);
  hid->setManufacturer("SKAR");
  hid->setPnp(0x02, 0x303A, 0x1001, 0x0210);
  hid->setHidInfo(0x00, 0x01);
  hid->setReportMap(const_cast<uint8_t *>(REPORT_MAP), sizeof(REPORT_MAP));
  keyboardReport = hid->getInputReport(1);
  consumerReport = hid->getInputReport(2);
  // The HID profile requires a battery service, but the board cannot measure one.
  hid->setBatteryLevel(100);
}

void setupBle() {
  NimBLEDevice::init("KeyBloom-C3");
  // Bonds stay valid with HID off, so a paired computer can still reconnect.
  NimBLEDevice::setSecurityAuth(true, false, true);
  NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);
  bleServer = NimBLEDevice::createServer();
  bleServer->setCallbacks(new ServerCallbacks());
  auto service = bleServer->createService(SERVICE_UUID);
  events = service->createCharacteristic(EVENT_UUID, NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::NOTIFY);
  events->setValue("START");
  auto control = service->createCharacteristic(CONTROL_UUID, NIMBLE_PROPERTY::WRITE);
  control->setCallbacks(new ControlCallbacks());
  if (hidEnabled) setupHid();
  bleServer->start();
  auto advertising = NimBLEDevice::getAdvertising();
  // Enable first: the name does not fit beside the 128-bit UUID.
  advertising->enableScanResponse(true);
  advertising->addServiceUUID(SERVICE_UUID);
  if (hidEnabled) {
    advertising->addServiceUUID(NimBLEUUID((uint16_t)0x1812));
    advertising->setAppearance(0x03C1); // Keyboard
  }
  advertising->setName("KeyBloom-C3");
  advertising->setMinInterval(160); // 100–200 ms during discovery
  advertising->setMaxInterval(320);
  advertising->start();
}

void emitButton(int index, bool down) {
  if (!appActive()) {
    if (hidEnabled) setKey(index < 6 ? index : index == 6 ? 8 : 11, down);
    return;
  }
  bool edges = edgesRequested();
  if (!edges && !down) return;
  const char *state = !edges ? "PRESSED" : down ? "DOWN" : "UP";
  char text[24];
  if (index < 6) snprintf(text, sizeof(text), "BUTTON %d %s", index + 1, state);
  else snprintf(text, sizeof(text), "ENC%d BUTTON %s", index - 5, state);
  sendEvent(text);
}

void emitRotation(int index, bool right) {
  if (!appActive()) {
    if (!hidEnabled) return;
    int key = 6 + index * 3 + right;
    // Keep room for the release; a half-sent tap would leave the key held.
    if (outgoingCount >= OUTGOING_SIZE - OUTGOING_RESERVED) return;
    setKey(key, true);
    setKey(key, false);
    return;
  }
  char text[24];
  snprintf(text, sizeof(text), "ENC%d %s", index + 1, right ? "RIGHT" : "LEFT");
  sendEvent(text, true);
}

void handleInputs() {
  uint32_t now = millis();
  for (int i = 0; i < 8; ++i) {
    bool raw = digitalRead(buttonPins[i]);
    auto &b = buttons[i];
    bool steady = raw == b.raw;
    if (!steady) {
      b.raw = raw;
      b.changed = now;
      lastActivity = now;
    }
    // Consume the entire wake click, including contact bounce and hold repeats.
    if (i == 6 && suppressWakeClick) {
      b.stable = raw;
      if (raw == HIGH && now - b.changed >= RELEASE_DEBOUNCE_MS) suppressWakeClick = false;
      continue;
    }
    // Presses count after two matching reads. Only the release waits out bounce, so
    // a bouncing press cannot be mistaken for a second one.
    if (raw == LOW && b.stable == HIGH && steady) {
      b.stable = LOW;
      b.pressed = b.repeated = now;
      emitButton(i, true);
    } else if (raw == HIGH && b.stable == LOW && now - b.changed >= RELEASE_DEBOUNCE_MS) {
      b.stable = HIGH;
      emitButton(i, false);
    } else if (raw == LOW && b.stable == LOW && appActive() && !edgesRequested() &&
               now - b.pressed >= REPEAT_DELAY && now - b.repeated >= REPEAT_RATE) {
      emitButton(i, true);
      b.repeated = now;
    }
    if (raw == LOW) lastActivity = now;
  }
  for (int i = 0; i < 2; ++i) {
    portENTER_CRITICAL(&encoderLock);
    int pending = encoders[i].pending;
    encoders[i].pending = 0;
    portEXIT_CRITICAL(&encoderLock);
    if (pending) lastActivity = now;
    for (; pending > 0; --pending) emitRotation(i, true);
    for (; pending < 0; ++pending) emitRotation(i, false);
  }
}

void handlePower() {
  uint32_t elapsed = millis() - lastActivity;
  bool idle = !usbActive && elapsed >= idleMs;
  bool canAdvertise = bleServer->getConnectedCount() < (hidEnabled ? 2 : 1);
  if (idle != idleMode || updateParams) {
    updateParams = false;
    idleMode = idle;
#if !defined(CONFIG_PM_ENABLE) || !CONFIG_PM_ENABLE
    // Stock Arduino builds usually disable dynamic power management. 80 MHz
    // keeps the BLE controller supported while reducing idle CPU consumption.
    setCpuFrequencyMhz(idle ? 80 : 160);
#endif
    for (uint16_t peer : bleServer->getPeerDevices()) {
      // Units: interval 1.25 ms, timeout 10 ms. Central may negotiate differently.
      bleServer->updateConnParams(peer, idle ? 80 : 12, idle ? 160 : 24, idle ? 4 : 0, 600);
    }
    auto advertising = NimBLEDevice::getAdvertising();
    if (canAdvertise) advertising->stop();
    advertising->setMinInterval(idle ? 1600 : 160);
    advertising->setMaxInterval(idle ? 2400 : 320);
    if (canAdvertise) advertising->start();
  }
  if (restartAdvertising) {
    restartAdvertising = false;
    if (canAdvertise) NimBLEDevice::startAdvertising();
  }
  if (!usbActive && sleepEnabled && elapsed >= sleepMs) {
    for (auto pin : buttonPins) if (digitalRead(pin) == LOW) return;
    sendEvent("KB SLEEP");
    flushOutgoing();
    delay(100); // Allow the sleep notification to leave before shutting down BLE.
    NimBLEDevice::deinit(true);
    // C3 deep-sleep GPIO wake supports GPIO 0–5 only; encoder 1 switch is GPIO 5.
    esp_deep_sleep_enable_gpio_wakeup(1ULL << 5, ESP_GPIO_WAKEUP_GPIO_LOW);
    gpio_pullup_en(GPIO_NUM_5);
    gpio_pulldown_dis(GPIO_NUM_5);
    esp_deep_sleep_start();
  }
}

void setup() {
  Serial.begin(115200);
  serialLine.reserve(80);
  controls = xQueueCreate(8, sizeof(ControlMessage));
  preferences.begin("keybloom", false);
  sleepEnabled = preferences.getBool("enabled", true);
  idleMs = preferences.getUInt("idle", 60000);
  sleepMs = preferences.getUInt("sleep", 600000);
  if (idleMs < 10000 || idleMs > 3600000 || sleepMs <= idleMs || sleepMs > 86400000) {
    idleMs = 60000;
    sleepMs = 600000;
  }
  hidEnabled = preferences.getBool("hid", false);
  if (preferences.isKey("keys")) setKeyMap(preferences.getString("keys").c_str());
  for (auto pin : buttonPins) pinMode(pin, INPUT_PULLUP);
  for (int i = 0; i < 2; ++i) {
    pinMode(encA[i], INPUT_PULLUP);
    pinMode(encB[i], INPUT_PULLUP);
    encoders[i].state = readEncoder(i);
    attachInterruptArg(encA[i], onEncoderChange, (void *)(intptr_t)i, CHANGE);
    attachInterruptArg(encB[i], onEncoderChange, (void *)(intptr_t)i, CHANGE);
  }
  suppressWakeClick = esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_GPIO;
  // PM depends on the Arduino core build. Never force manual light-sleep with BLE.
#if defined(CONFIG_PM_ENABLE) && CONFIG_PM_ENABLE
  esp_pm_config_t pm = {};
  pm.max_freq_mhz = 160;
  pm.min_freq_mhz = 40;
#if defined(CONFIG_FREERTOS_USE_TICKLESS_IDLE) && CONFIG_FREERTOS_USE_TICKLESS_IDLE && defined(CONFIG_BT_CTRL_MODEM_SLEEP) && CONFIG_BT_CTRL_MODEM_SLEEP
  pm.light_sleep_enable = true;
#endif
  esp_pm_configure(&pm);
#endif
  setupBle();
  lastActivity = millis();
}

void loop() {
  handleSerial();
  handleControl();
  handleInputs();
  flushOutgoing();
  handlePower();
  // Yield to the RTOS/BLE tasks; encoders are counted by interrupts meanwhile.
  delay(1);
}
