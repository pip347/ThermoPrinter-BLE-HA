#include "thermo_printer.h"

#include "esphome/core/application.h"
#include "esphome/core/helpers.h"
#include "esphome/core/log.h"

#include <algorithm>
#include <cctype>
#include <cinttypes>
#include <cstring>

#include "captured_raster.h"

#ifdef USE_ESP32

namespace esphome::thermo_printer {

static const char *const TAG = "thermo_printer";

static const espbt::ESPBTUUID SERVICE_UUID = espbt::ESPBTUUID::from_uint16(0xFFE0);
static const espbt::ESPBTUUID WRITE_UUID = espbt::ESPBTUUID::from_uint16(0xFFE1);
static const espbt::ESPBTUUID NOTIFY_UUID = espbt::ESPBTUUID::from_uint16(0xFFE2);

static constexpr uint16_t FALLBACK_WRITE_HANDLE = 0x0025;
static constexpr uint16_t FALLBACK_NOTIFY_HANDLE = 0x0026;
static constexpr uint16_t PRINT_WIDTH_DOTS = 424;
static constexpr uint16_t PRINT_HEIGHT_ROWS = 140;
static constexpr uint16_t RASTER_PAYLOAD_BYTES = 53;
static constexpr uint32_t LINE_INTERVAL_MS = 50;

void ThermoPrinter::setup() {
  ESP_LOGI(TAG, "Thermo Printer external component setup");
  this->enable_loop();
  this->publish_status_("DISCONNECTED");
}

void ThermoPrinter::dump_config() {
  ESP_LOGCONFIG(TAG, "Thermo Printer");
  ESP_LOGCONFIG(TAG, "  Write characteristic: FFE1");
  ESP_LOGCONFIG(TAG, "  Notify characteristic: FFE2");
  ESP_LOGCONFIG(TAG, "  Raster width: %u dots", PRINT_WIDTH_DOTS);
  ESP_LOGCONFIG(TAG, "  Raster height: %u rows", PRINT_HEIGHT_ROWS);
}

void ThermoPrinter::enable_notifications_() {
  if (this->parent() == nullptr) {
    return;
  }
  esp_err_t notify_status =
      this->parent()->register_for_notify(this->notify_handle_);
  ESP_LOGI(TAG,
           "FFE2 notification registration handle=0x%04X: %s",
           this->notify_handle_, esp_err_to_name(notify_status));

  esp_gattc_descr_elem_t descriptors[10];
  uint16_t descriptor_count = 10;
  esp_gatt_status_t descriptor_status =
      esp_ble_gattc_get_all_descr(
          this->parent()->get_gattc_if(),
          this->parent()->get_conn_id(),
          this->notify_handle_,
          descriptors,
          &descriptor_count,
          0);
  ESP_LOGI(TAG,
           "FFE2 descriptor discovery status=%d count=%u",
           descriptor_status, descriptor_count);

  this->cccd_handle_ = 0;
  for (uint16_t i = 0; i < descriptor_count; i++) {
    ESP_LOGI(TAG,
             "FFE2 descriptor[%u] handle=0x%04X len=%u",
             i, descriptors[i].handle, descriptors[i].uuid.len);
    if (descriptors[i].uuid.len == 2 &&
        descriptors[i].uuid.uuid.uuid16 == ESP_GATT_UUID_CHAR_CLIENT_CONFIG) {
      this->cccd_handle_ = descriptors[i].handle;
      ESP_LOGI(TAG,
               "FFE2 CCCD discovered handle=0x%04X",
               this->cccd_handle_);
      break;
    }
  }

  if (this->cccd_handle_ == 0) {
    ESP_LOGW(TAG, "FFE2 0x2902 CCCD descriptor not found");
    this->cccd_write_pending_ = false;
    return;
  }

  this->cccd_write_pending_ = true;
  this->cccd_write_due_millis_ = millis() + 100;
}

void ThermoPrinter::loop() {
  if (this->cccd_write_pending_ &&
      millis() >= this->cccd_write_due_millis_) {
    if (this->parent() != nullptr &&
        this->parent()->connected()) {
      this->cccd_write_pending_ = false;
      uint8_t cccd_enable[2] = {0x01, 0x00};
      esp_err_t cccd_status = esp_ble_gattc_write_char_descr(
          this->parent()->get_gattc_if(),
          this->parent()->get_conn_id(),
          this->cccd_handle_,
          sizeof(cccd_enable),
          cccd_enable,
          ESP_GATT_WRITE_TYPE_RSP,
          ESP_GATT_AUTH_REQ_NONE);
      ESP_LOGI(TAG,
               "FFE2 CCCD 0x%04X write: %s",
               this->cccd_handle_,
               esp_err_to_name(cccd_status));
    } else {
      this->cccd_write_due_millis_ = millis() + 500;
    }
  }

  if (this->state_ == PrintState::WAIT_CONNECT) {
    if (this->node_state == espbt::ClientState::ESTABLISHED &&
        this->write_handle_ != 0 &&
        this->parent() != nullptr &&
        this->parent()->connected()) {
      this->send_init_();
    }
    return;
  }

  if (this->state_ == PrintState::IDLE ||
      this->state_ == PrintState::DONE ||
      this->state_ == PrintState::WAIT_END) {
    if (this->state_ == PrintState::WAIT_END &&
        millis() >= this->next_action_millis_) {
      this->send_end_();
    }
    return;
  }

  if (millis() < this->pause_until_millis_) {
    return;
  }

  if (millis() < this->next_action_millis_) {
    return;
  }

  switch (this->state_) {
    case PrintState::WAIT_HANDSHAKE_A:
      this->send_handshake_a_();
      break;
    case PrintState::WAIT_HANDSHAKE_B:
      this->send_handshake_b_();
      break;
    case PrintState::WAIT_START:
      this->send_start_();
      break;
    case PrintState::SEND_LINES:
      if (this->single_capture_line_) {
        this->send_capture_line_();
        this->single_capture_line_ = false;
        this->state_ = PrintState::WAIT_END;
        this->next_action_millis_ = millis() + 30000;
        break;
      }
      if (this->captured_replay_) {
        this->send_line_(this->line_number_);
        this->line_number_++;
        if (this->line_number_ >= PRINT_HEIGHT_ROWS) {
          this->state_ = PrintState::WAIT_END;
          this->next_action_millis_ = millis() + 30000;
        } else if (this->line_number_ < PRINT_HEIGHT_ROWS) {
          this->next_action_millis_ =
              millis() + CAPTURED_LINE_INTERVAL_MS[this->line_number_];
        }
        break;
      }
      this->send_line_(this->line_number_);
      this->line_number_++;
      this->next_action_millis_ = millis() + LINE_INTERVAL_MS;
      if (this->line_number_ >= PRINT_HEIGHT_ROWS) {
        this->state_ = PrintState::WAIT_END;
        this->next_action_millis_ = millis() + 30000;
      }
      break;
    default:
      break;
  }
}

void ThermoPrinter::publish_status_(const std::string &status) {
  ESP_LOGI(TAG, "Status: %s", status.c_str());
  if (this->status_text_sensor_ != nullptr) {
    this->status_text_sensor_->publish_state(status);
  }
}

void ThermoPrinter::connect() {
  this->publish_status_("CONNECT");
  if (this->parent() != nullptr) {
    this->parent()->set_enabled(true);
    this->parent()->connect();
  }
}

void ThermoPrinter::disconnect() {
  this->state_ = PrintState::IDLE;
  this->captured_replay_ = false;
  this->single_capture_line_ = false;
  this->publish_status_("DISCONNECTED");
  if (this->parent() != nullptr) {
    this->parent()->disconnect();
  }
}

void ThermoPrinter::print_text(const std::string &text) {
  if (this->state_ == PrintState::INIT ||
      this->state_ == PrintState::WAIT_HANDSHAKE_A ||
      this->state_ == PrintState::HANDSHAKE_A ||
      this->state_ == PrintState::WAIT_HANDSHAKE_B ||
      this->state_ == PrintState::HANDSHAKE_B ||
      this->state_ == PrintState::WAIT_START ||
      this->state_ == PrintState::START ||
      this->state_ == PrintState::SEND_LINES ||
      this->state_ == PrintState::WAIT_END) {
    ESP_LOGW(TAG, "Print already in progress");
    return;
  }

  this->print_text_ = text;
  this->line_number_ = 0;
  this->captured_replay_ = false;
  this->single_capture_line_ = false;
  this->init_retry_count_ = 0;
  this->handshake_a_retry_count_ = 0;
  this->handshake_b_retry_count_ = 0;
  this->build_text_rows_();
  this->publish_status_("BUSY");

  if (this->parent() == nullptr) {
    ESP_LOGE(TAG, "BLE parent is not configured");
    this->publish_status_("ERROR");
    return;
  }

  this->parent()->set_enabled(true);
  if (this->write_handle_ == 0) {
    auto *write_characteristic =
        this->parent()->get_characteristic(SERVICE_UUID, WRITE_UUID);
    auto *notify_characteristic =
        this->parent()->get_characteristic(SERVICE_UUID, NOTIFY_UUID);
    this->write_handle_ =
        write_characteristic != nullptr ? write_characteristic->handle :
                                          FALLBACK_WRITE_HANDLE;
    this->notify_handle_ =
        notify_characteristic != nullptr ? notify_characteristic->handle :
                                           FALLBACK_NOTIFY_HANDLE;
    ESP_LOGI(TAG,
             "Lazily discovered FFE1=0x%04X FFE2=0x%04X",
             this->write_handle_, this->notify_handle_);
    this->enable_notifications_();
  }

  if (!this->parent()->connected()) {
    this->state_ = PrintState::WAIT_CONNECT;
    this->parent()->connect();
    return;
  }

  this->send_init_();
}

void ThermoPrinter::print_capture_line() {
  if (this->state_ == PrintState::INIT ||
      this->state_ == PrintState::WAIT_HANDSHAKE_A ||
      this->state_ == PrintState::HANDSHAKE_A ||
      this->state_ == PrintState::WAIT_HANDSHAKE_B ||
      this->state_ == PrintState::HANDSHAKE_B ||
      this->state_ == PrintState::WAIT_START ||
      this->state_ == PrintState::START ||
      this->state_ == PrintState::SEND_LINES ||
      this->state_ == PrintState::WAIT_END) {
    ESP_LOGW(TAG, "Print already in progress");
    return;
  }

  this->line_number_ = 20;
  this->init_retry_count_ = 0;
  this->handshake_a_retry_count_ = 0;
  this->handshake_b_retry_count_ = 0;
  this->single_capture_line_ = true;
  this->publish_status_("BUSY");

  if (this->parent() == nullptr) {
    ESP_LOGE(TAG, "BLE parent is not configured");
    this->publish_status_("ERROR");
    return;
  }

  this->parent()->set_enabled(true);
  if (!this->parent()->connected()) {
    this->state_ = PrintState::WAIT_CONNECT;
    this->parent()->connect();
    return;
  }

  this->send_init_();
}

void ThermoPrinter::subscribe_notifications() {
  if (this->parent() == nullptr ||
      !this->parent()->connected() ||
      this->notify_handle_ == 0) {
    ESP_LOGW(TAG, "Cannot subscribe: connected=%d notify_handle=0x%04X",
             this->parent() != nullptr && this->parent()->connected(),
             this->notify_handle_);
    return;
  }
  this->enable_notifications_();
}

void ThermoPrinter::print_capture_replay() {
  if (this->state_ == PrintState::INIT ||
      this->state_ == PrintState::WAIT_HANDSHAKE_A ||
      this->state_ == PrintState::HANDSHAKE_A ||
      this->state_ == PrintState::WAIT_HANDSHAKE_B ||
      this->state_ == PrintState::HANDSHAKE_B ||
      this->state_ == PrintState::WAIT_START ||
      this->state_ == PrintState::START ||
      this->state_ == PrintState::SEND_LINES ||
      this->state_ == PrintState::WAIT_END) {
    ESP_LOGW(TAG, "Print already in progress");
    return;
  }

  this->line_number_ = 0;
  this->init_retry_count_ = 0;
  this->handshake_a_retry_count_ = 0;
  this->handshake_b_retry_count_ = 0;
  this->single_capture_line_ = false;
  this->captured_replay_ = true;
  this->publish_status_("BUSY");

  if (this->parent() == nullptr) {
    ESP_LOGE(TAG, "BLE parent is not configured");
    this->publish_status_("ERROR");
    return;
  }

  this->parent()->set_enabled(true);
  if (!this->parent()->connected()) {
    this->state_ = PrintState::WAIT_CONNECT;
    this->parent()->connect();
    return;
  }

  this->send_init_();
}

bool ThermoPrinter::write_(const std::vector<uint8_t> &frame) {
  if (this->parent() == nullptr ||
      !this->parent()->connected() ||
      this->write_handle_ == 0) {
    ESP_LOGW(TAG, "Cannot write: connected=%d handle=0x%04X",
             this->parent() != nullptr && this->parent()->connected(),
             this->write_handle_);
    return false;
  }

  esp_err_t status = esp_ble_gattc_write_char(
      this->parent()->get_gattc_if(),
      this->parent()->get_conn_id(),
      this->write_handle_,
      frame.size(),
      const_cast<uint8_t *>(frame.data()),
      ESP_GATT_WRITE_TYPE_NO_RSP,
      ESP_GATT_AUTH_REQ_NONE);

  if (status != ESP_OK) {
    ESP_LOGW(TAG, "Write at handle 0x%04X failed: %s",
             this->write_handle_, esp_err_to_name(status));
  }
  return status == ESP_OK;
}

void ThermoPrinter::send_init_() {
  static const std::vector<uint8_t> frame = {
      0x5A, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00,
      0x00, 0x00, 0x00, 0x00, 0x00};
  ESP_LOGI(TAG, "Sending INIT");
  if (this->write_(frame)) {
    this->init_retry_count_++;
    this->state_ = PrintState::WAIT_HANDSHAKE_A;
    this->next_action_millis_ = millis() + 500;
  }
}

void ThermoPrinter::send_handshake_a_() {
  static const std::vector<uint8_t> frame = {
      0x5A, 0x0A, 0xFC, 0xE4, 0xAB, 0x39, 0x0E,
      0x50, 0xBD, 0x8E, 0x03, 0x08};
  ESP_LOGI(TAG, "Sending HANDSHAKE A");
  if (this->write_(frame)) {
    this->handshake_a_retry_count_++;
    this->state_ = PrintState::WAIT_HANDSHAKE_B;
    this->next_action_millis_ = millis() + 500;
  }
}

void ThermoPrinter::send_handshake_b_() {
  static const std::vector<uint8_t> frame = {
      0x5A, 0x0B, 0x78, 0xDC, 0x8B, 0x77, 0x37,
      0xEF, 0x1D, 0x9C, 0xDD, 0x96};
  ESP_LOGI(TAG, "Sending HANDSHAKE B");
  if (this->write_(frame)) {
    this->handshake_b_retry_count_++;
    this->state_ = PrintState::WAIT_START;
    this->next_action_millis_ = millis() + 42225;
    ESP_LOGI(TAG,
             "Waiting for captured-style 5A0B->START interval (%" PRIu32 " ms)",
             42225);
  }
}

void ThermoPrinter::send_start_() {
  static const std::vector<uint8_t> frame = {
      0x5A, 0x04, 0x00, 0x8C, 0x00, 0x00, 0xFF,
      0x00, 0x00, 0x00, 0x00, 0x00};
  ESP_LOGI(TAG, "Sending START");
  if (this->write_(frame)) {
    this->state_ = PrintState::SEND_LINES;
    this->line_number_ = 0;
    this->next_action_millis_ = millis();
  }
}

void ThermoPrinter::send_line_(uint16_t line_number) {
  std::vector<uint8_t> frame = this->build_line_frame_(line_number);
  if (!this->write_(frame)) {
    ESP_LOGW(TAG, "LINE %u write failed", line_number);
  } else if (line_number == 0 || line_number == PRINT_HEIGHT_ROWS - 1) {
    ESP_LOGI(TAG, "LINE %u write OK", line_number);
  }
}

void ThermoPrinter::send_end_() {
  static const std::vector<uint8_t> frame = {
      0x5A, 0x04, 0x00, 0x8C, 0x01, 0x00, 0x00,
      0x00, 0x00, 0x00, 0x00, 0x00};
  ESP_LOGI(TAG, "Sending END");
  if (this->write_(frame)) {
    this->publish_status_("DONE");
  } else {
    this->publish_status_("END_FAILED");
  }
  this->captured_replay_ = false;
  this->single_capture_line_ = false;
  this->state_ = PrintState::DONE;
}

void ThermoPrinter::send_capture_line_() {
  static const std::vector<uint8_t> frame = {
      0x55, 0x00, 0x14, 0x0F, 0xFE, 0x7F, 0xFF, 0xFF, 0xFC, 0xFF,
      0xFF, 0xFF, 0xFB, 0xFF, 0xFF, 0xFF, 0xF3, 0xFF, 0xFF, 0xFC,
      0x7F, 0xFF, 0xFF, 0xFC, 0xFF, 0xFF, 0xFF, 0xF1, 0xFF, 0xFF,
      0xFF, 0xF3, 0xFF, 0xFF, 0xFF, 0xCF, 0xFF, 0xFF, 0xFF, 0x8F,
      0xFF, 0xFF, 0xFE, 0x3F, 0xFF, 0xFF, 0xFE, 0x7F, 0xFF, 0xFF,
      0x80, 0x01, 0xFF, 0xFF, 0xFF, 0xF1, 0xFF};
  ESP_LOGI(TAG, "Sending exact captured HCI line 20");
  if (this->write_(frame)) {
    ESP_LOGI(TAG, "Captured LINE 20 write OK");
  } else {
    ESP_LOGW(TAG, "Captured LINE 20 write failed");
  }
}

void ThermoPrinter::set_pause_(uint32_t milliseconds) {
  this->pause_until_millis_ = millis() + milliseconds;
  ESP_LOGI(TAG, "Pause raster for %" PRIu32 " ms", milliseconds);
}

std::vector<uint8_t> ThermoPrinter::build_line_frame_(uint16_t line_number) {
  std::vector<uint8_t> frame(57, 0);
  frame[0] = 0x55;
  frame[1] = (line_number >> 8) & 0xFF;
  frame[2] = line_number & 0xFF;
  frame[56] = 0x00;

  if (this->captured_replay_ && line_number < PRINT_HEIGHT_ROWS) {
    for (uint16_t byte_index = 0; byte_index < RASTER_PAYLOAD_BYTES; byte_index++) {
      frame[3 + byte_index] =
          CAPTURED_RASTER[line_number][byte_index];
    }
  } else if (line_number < this->text_rows_.size()) {
    for (uint16_t byte_index = 0; byte_index < RASTER_PAYLOAD_BYTES; byte_index++) {
      frame[3 + byte_index] = this->text_rows_[line_number][byte_index];
    }
  }

  return frame;
}

void ThermoPrinter::build_text_rows_() {
  this->text_rows_.assign(PRINT_HEIGHT_ROWS,
                          std::vector<uint8_t>(RASTER_PAYLOAD_BYTES, 0));

  std::vector<std::string> lines;
  std::string current;

  auto push_current = [&]() {
    lines.push_back(current);
    current.clear();
  };

  for (size_t pos = 0; pos < this->print_text_.size();) {
    unsigned char c = static_cast<unsigned char>(this->print_text_[pos]);
    uint32_t cp = c;
    size_t consumed = 1;

    if (c < 0x80) {
      cp = c;
    } else if ((c & 0xE0) == 0xC0 && pos + 1 < this->print_text_.size()) {
      cp = ((c & 0x1F) << 6) |
           (static_cast<unsigned char>(this->print_text_[pos + 1]) & 0x3F);
      consumed = 2;
    } else {
      cp = '?';
    }
    pos += consumed;

    if (cp == '\n') {
      lines.push_back(current);
      current.clear();
      continue;
    }

    if (cp >= 'a' && cp <= 'z') {
      cp -= 32;
    } else if (cp > 126) {
      cp = '?';
    }

    if (!current.empty() &&
        static_cast<int>(current.size()) * 6 + 6 > PRINT_WIDTH_DOTS) {
      push_current();
    }
    current.push_back(static_cast<char>(cp));
  }

  if (!current.empty() || lines.empty()) {
    lines.push_back(current);
  }
  if (lines.size() > 9) {
    lines.resize(9);
  }

  auto glyph = [](uint32_t cp, uint8_t g[5]) {
    switch (cp) {
      case 'A': g[0]=0x7E; g[1]=0x11; g[2]=0x11; g[3]=0x11; g[4]=0x7E; break;
      case 'B': g[0]=0x7F; g[1]=0x49; g[2]=0x49; g[3]=0x49; g[4]=0x36; break;
      case 'C': g[0]=0x3E; g[1]=0x41; g[2]=0x41; g[3]=0x41; g[4]=0x22; break;
      case 'D': g[0]=0x7F; g[1]=0x41; g[2]=0x41; g[3]=0x22; g[4]=0x1C; break;
      case 'E': g[0]=0x7F; g[1]=0x49; g[2]=0x49; g[3]=0x49; g[4]=0x41; break;
      case 'F': g[0]=0x7F; g[1]=0x09; g[2]=0x09; g[3]=0x09; g[4]=0x01; break;
      case 'G': g[0]=0x3E; g[1]=0x41; g[2]=0x51; g[3]=0x51; g[4]=0x32; break;
      case 'H': g[0]=0x7F; g[1]=0x08; g[2]=0x08; g[3]=0x08; g[4]=0x7F; break;
      case 'I': g[0]=0x00; g[1]=0x41; g[2]=0x7F; g[3]=0x41; g[4]=0x00; break;
      case 'J': g[0]=0x20; g[1]=0x40; g[2]=0x41; g[3]=0x3F; g[4]=0x01; break;
      case 'K': g[0]=0x7F; g[1]=0x08; g[2]=0x14; g[3]=0x22; g[4]=0x41; break;
      case 'L': g[0]=0x7F; g[1]=0x40; g[2]=0x40; g[3]=0x40; g[4]=0x40; break;
      case 'M': g[0]=0x7F; g[1]=0x02; g[2]=0x0C; g[3]=0x02; g[4]=0x7F; break;
      case 'N': g[0]=0x7F; g[1]=0x04; g[2]=0x08; g[3]=0x10; g[4]=0x7F; break;
      case 'O': g[0]=0x3E; g[1]=0x41; g[2]=0x41; g[3]=0x41; g[4]=0x3E; break;
      case 'P': g[0]=0x7F; g[1]=0x09; g[2]=0x09; g[3]=0x09; g[4]=0x06; break;
      case 'Q': g[0]=0x3E; g[1]=0x41; g[2]=0x51; g[3]=0x21; g[4]=0x5E; break;
      case 'R': g[0]=0x7F; g[1]=0x09; g[2]=0x19; g[3]=0x29; g[4]=0x46; break;
      case 'S': g[0]=0x46; g[1]=0x49; g[2]=0x49; g[3]=0x49; g[4]=0x31; break;
      case 'T': g[0]=0x01; g[1]=0x01; g[2]=0x7F; g[3]=0x01; g[4]=0x01; break;
      case 'U': g[0]=0x3F; g[1]=0x40; g[2]=0x40; g[3]=0x40; g[4]=0x3F; break;
      case 'V': g[0]=0x1F; g[1]=0x20; g[2]=0x40; g[3]=0x20; g[4]=0x1F; break;
      case 'W': g[0]=0x7F; g[1]=0x20; g[2]=0x10; g[3]=0x20; g[4]=0x7F; break;
      case 'X': g[0]=0x63; g[1]=0x14; g[2]=0x08; g[3]=0x14; g[4]=0x63; break;
      case 'Y': g[0]=0x03; g[1]=0x04; g[2]=0x78; g[3]=0x04; g[4]=0x03; break;
      case 'Z': g[0]=0x61; g[1]=0x51; g[2]=0x49; g[3]=0x45; g[4]=0x43; break;
      case '0': g[0]=0x3E; g[1]=0x51; g[2]=0x49; g[3]=0x45; g[4]=0x3E; break;
      case '1': g[0]=0x00; g[1]=0x42; g[2]=0x7F; g[3]=0x40; g[4]=0x00; break;
      case '2': g[0]=0x42; g[1]=0x61; g[2]=0x51; g[3]=0x49; g[4]=0x46; break;
      case '3': g[0]=0x21; g[1]=0x41; g[2]=0x45; g[3]=0x4B; g[4]=0x31; break;
      case '4': g[0]=0x18; g[1]=0x14; g[2]=0x12; g[3]=0x7F; g[4]=0x10; break;
      case '5': g[0]=0x27; g[1]=0x45; g[2]=0x45; g[3]=0x45; g[4]=0x39; break;
      case '6': g[0]=0x3C; g[1]=0x4A; g[2]=0x49; g[3]=0x49; g[4]=0x30; break;
      case '7': g[0]=0x01; g[1]=0x71; g[2]=0x09; g[3]=0x05; g[4]=0x03; break;
      case '8': g[0]=0x36; g[1]=0x49; g[2]=0x49; g[3]=0x49; g[4]=0x36; break;
      case '9': g[0]=0x06; g[1]=0x49; g[2]=0x49; g[3]=0x29; g[4]=0x1E; break;
      case '.': g[0]=0x00; g[1]=0x00; g[2]=0x60; g[3]=0x60; g[4]=0x00; break;
      case ',': g[0]=0x00; g[1]=0x50; g[2]=0x30; g[3]=0x00; g[4]=0x00; break;
      case '-': g[0]=0x08; g[1]=0x08; g[2]=0x08; g[3]=0x08; g[4]=0x08; break;
      case ':': g[0]=0x00; g[1]=0x36; g[2]=0x36; g[3]=0x00; g[4]=0x00; break;
      case '?': g[0]=0x02; g[1]=0x01; g[2]=0x51; g[3]=0x09; g[4]=0x06; break;
      case '!': g[0]=0x00; g[1]=0x00; g[2]=0x5F; g[3]=0x00; g[4]=0x00; break;
      default:
        g[0]=0x00; g[1]=0x20; g[2]=0x54; g[3]=0x08; g[4]=0x00;
        break;
    }
  };

  const int line_height = 9;
  const int total_height = static_cast<int>(lines.size()) * line_height;
  const int base_y = (PRINT_HEIGHT_ROWS - total_height) / 2;

  for (size_t line_index = 0; line_index < lines.size(); line_index++) {
    const std::string &line = lines[line_index];
    int line_width = static_cast<int>(line.size()) * 6;
    int x = (PRINT_WIDTH_DOTS - line_width) / 2;
    int y_base = base_y + static_cast<int>(line_index) * line_height;

    for (char c : line) {
      uint8_t glyph_pixels[5] = {0};
      glyph(static_cast<uint32_t>(static_cast<unsigned char>(c)), glyph_pixels);
      for (int gy = 0; gy < 7; gy++) {
        for (int gx = 0; gx < 5; gx++) {
          bool on = (glyph_pixels[gx] & (1 << gy)) != 0;
          if (!on) {
            continue;
          }
          int dot_x = x + gx;
          int dot_y = y_base + gy;
          if (dot_x >= 0 && dot_x < PRINT_WIDTH_DOTS &&
              dot_y >= 0 && dot_y < PRINT_HEIGHT_ROWS) {
            this->text_rows_[dot_y][dot_x / 8] |=
                static_cast<uint8_t>(1 << (7 - (dot_x % 8)));
          }
        }
      }
      x += 6;
    }
  }
}

void ThermoPrinter::gattc_event_handler(esp_gattc_cb_event_t event,
                                       esp_gatt_if_t gattc_if,
                                       esp_ble_gattc_cb_param_t *param) {
  switch (event) {
    case ESP_GATTC_SEARCH_CMPL_EVT: {
      auto *write_characteristic =
          this->parent()->get_characteristic(SERVICE_UUID, WRITE_UUID);
      auto *notify_characteristic =
          this->parent()->get_characteristic(SERVICE_UUID, NOTIFY_UUID);

      this->write_handle_ =
          write_characteristic != nullptr ? write_characteristic->handle :
                                            FALLBACK_WRITE_HANDLE;
      this->notify_handle_ =
          notify_characteristic != nullptr ? notify_characteristic->handle :
                                             FALLBACK_NOTIFY_HANDLE;

      ESP_LOGI(TAG,
               "FFE1 write handle=0x%04X FFE2 notify handle=0x%04X",
               this->write_handle_, this->notify_handle_);
      this->publish_status_("CONNECTED");
      this->enable_notifications_();

      esp_err_t local_mtu = esp_ble_gatt_set_local_mtu(128);
      ESP_LOGI(TAG, "Local MTU 128: %s", esp_err_to_name(local_mtu));
      esp_err_t mtu_status = esp_ble_gattc_send_mtu_req(
          this->parent()->get_gattc_if(),
          this->parent()->get_conn_id());
      ESP_LOGI(TAG, "MTU request: %s", esp_err_to_name(mtu_status));
      break;
    }

    case ESP_GATTC_REG_FOR_NOTIFY_EVT:
      if (param->reg_for_notify.status == ESP_GATT_OK &&
          param->reg_for_notify.handle == this->notify_handle_) {
        this->node_state = espbt::ClientState::ESTABLISHED;
        this->publish_status_("CONNECTED");
        ESP_LOGI(TAG, "FFE2 notifications established");
      } else {
        ESP_LOGW(TAG,
                 "FFE2 notification registration failed: status=%d handle=0x%04X",
                 param->reg_for_notify.status,
                 param->reg_for_notify.handle);
      }
      break;

    case ESP_GATTC_NOTIFY_EVT:
      if (param->notify.handle != this->notify_handle_) {
        break;
      }

      {
        std::string status;
        char pair[3];
        for (uint16_t i = 0; i < param->notify.value_len; i++) {
          snprintf(pair, sizeof(pair), "%02X", param->notify.value[i]);
          status += pair;
        }
        ESP_LOGI(TAG, "Notify: %s", status.c_str());
        this->publish_status_(status);

        if (status.rfind("5A01", 0) == 0 &&
            this->state_ == PrintState::WAIT_HANDSHAKE_A) {
          this->send_handshake_a_();
        } else if (status.rfind("5A0A", 0) == 0 &&
                   this->state_ == PrintState::WAIT_HANDSHAKE_B) {
          this->send_handshake_b_();
        } else if (status.rfind("5A0B", 0) == 0 &&
                   this->state_ == PrintState::WAIT_START) {
          this->send_start_();
        } else if (status.rfind("5A06", 0) == 0 &&
                   (this->state_ == PrintState::SEND_LINES ||
                    this->state_ == PrintState::WAIT_END)) {
          this->send_end_();
        } else if (status.rfind("5A07", 0) == 0) {
          this->set_pause_(590);
        }
      }
      break;

    case ESP_GATTC_WRITE_CHAR_EVT:
      ESP_LOGI(TAG, "Write handle=0x%04X status=%d",
               param->write.handle, param->write.status);
      break;

    case ESP_GATTC_WRITE_DESCR_EVT:
      ESP_LOGI(TAG, "Descriptor write handle=0x%04X status=%d",
               param->write.handle, param->write.status);
      if (param->write.status == ESP_GATT_OK &&
          param->write.handle == this->cccd_handle_) {
        this->publish_status_("CONNECTED");
        ESP_LOGI(TAG,
                 "FFE2 CCCD 0x%04X notifications enabled",
                 this->cccd_handle_);
      }
      break;

    case ESP_GATTC_DISCONNECT_EVT:
      this->write_handle_ = 0;
      this->notify_handle_ = 0;
      this->cccd_handle_ = 0;
      this->cccd_write_pending_ = false;
      this->cccd_write_due_millis_ = 0;
      this->node_state = espbt::ClientState::IDLE;
      this->state_ = PrintState::IDLE;
      this->publish_status_("DISCONNECTED");
      break;

    default:
      break;
  }
}

}  // namespace esphome::thermo_printer

#endif
