#pragma once

#include "esphome/components/ble_client/ble_client.h"
#include "esphome/components/esp32_ble_tracker/esp32_ble_tracker.h"
#include "esphome/components/text_sensor/text_sensor.h"
#include "esphome/core/component.h"
#include "esphome/core/log.h"

#include <cstdint>
#include <string>
#include <vector>

#include <esp_gattc_api.h>

#ifdef USE_ESP32

namespace esphome::thermo_printer {

namespace espbt = esphome::esp32_ble_tracker;

class ThermoPrinter : public ble_client::BLEClientNode, public Component {
 public:
  void setup() override;
  void loop() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::BLUETOOTH; }

  void gattc_event_handler(esp_gattc_cb_event_t event, esp_gatt_if_t gattc_if,
                           esp_ble_gattc_cb_param_t *param) override;

  void set_status_text_sensor(text_sensor::TextSensor *status) {
    this->status_text_sensor_ = status;
  }

  void print_text(const std::string &text);
  void print_capture_line();
  void print_capture_replay();
  void subscribe_notifications();
  void connect();
  void disconnect();

 protected:
  enum class PrintState : uint8_t {
    IDLE,
    WAIT_CONNECT,
    INIT,
    WAIT_HANDSHAKE_A,
    HANDSHAKE_A,
    WAIT_HANDSHAKE_B,
    HANDSHAKE_B,
    WAIT_START,
    START,
    SEND_LINES,
    WAIT_END,
    DONE,
  };

  void publish_status_(const std::string &status);
  bool write_(const std::vector<uint8_t> &frame);
  void send_init_();
  void send_handshake_a_();
  void send_handshake_b_();
  void send_start_();
  void send_line_(uint16_t line_number);
  void send_end_();
  void send_capture_line_();
  void enable_notifications_();
  void build_text_rows_();
  std::vector<uint8_t> build_line_frame_(uint16_t line_number);
  void set_pause_(uint32_t milliseconds);

  text_sensor::TextSensor *status_text_sensor_{nullptr};

  uint16_t write_handle_{0};
  uint16_t notify_handle_{0};
  uint16_t cccd_handle_{0};
  PrintState state_{PrintState::IDLE};
  uint32_t next_action_millis_{0};
  uint32_t pause_until_millis_{0};
  uint16_t line_number_{0};
  std::string print_text_;
  std::vector<std::vector<uint8_t>> text_rows_;
  bool single_capture_line_{false};
  bool captured_replay_{false};
  uint8_t init_retry_count_{0};
  uint8_t handshake_a_retry_count_{0};
  uint8_t handshake_b_retry_count_{0};
  bool cccd_write_pending_{false};
  uint32_t cccd_write_due_millis_{0};
};

}  // namespace esphome::thermo_printer

#endif
