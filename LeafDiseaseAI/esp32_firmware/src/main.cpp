#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <esp_camera.h>
#include <ArduinoJson.h>

// Replace with your network credentials
const char* ssid = "YOUR_WIFI_SSID";
const char* password = "YOUR_WIFI_PASSWORD";

// Replace with the IP/URL of your FastAPI server
const char* serverName = "http://192.168.1.100:8000/api/v1/frames/submit";

// Camera PIN configurations for AI-Thinker ESP32-CAM
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

const String DEVICE_ID = "esp32_node_01";
void initCamera();
void connectWiFi();

void setup() {
  Serial.begin(115200);
  delay(1000);
  
  connectWiFi();
  initCamera();
}

void loop() {
  // We simulate a session of scanning a leaf with 5 rapid frames
  String sessionId = "session_" + String(millis());
  Serial.println("Starting new scan session: " + sessionId);
  
  // Burst capture 5 frames
  for(int i = 0; i < 5; i++) {
    camera_fb_t * fb = esp_camera_fb_get();
    if(!fb) {
      Serial.println("Camera capture failed");
      delay(1000);
      continue;
    }
    
    Serial.printf("Captured frame %d, sending...\n", i+1);
    
    // Send to backend
    HTTPClient http;
    http.begin(serverName);
    
    // We must send multipart/form-data for image buffer + metadata
    String boundary = "Esp32Boundary";
    http.addHeader("Content-Type", "multipart/form-data; boundary=" + boundary);
    
    String head = "--" + boundary + "\r\n";
    head += "Content-Disposition: form-data; name=\"device_id\"\r\n\r\n" + DEVICE_ID + "\r\n";
    head += "--" + boundary + "\r\n";
    head += "Content-Disposition: form-data; name=\"session_id\"\r\n\r\n" + sessionId + "\r\n";
    head += "--" + boundary + "\r\n";
    head += "Content-Disposition: form-data; name=\"frame_index\"\r\n\r\n" + String(i) + "\r\n";
    head += "--" + boundary + "\r\n";
    head += "Content-Disposition: form-data; name=\"file\"; filename=\"frame.jpg\"\r\n";
    head += "Content-Type: image/jpeg\r\n\r\n";
    
    String tail = "\r\n--" + boundary + "--\r\n";
    
    uint32_t length = head.length() + fb->len + tail.length();
    
    uint8_t *bodyBuffer = (uint8_t*)malloc(length);
    if(bodyBuffer) {
      memcpy(bodyBuffer, head.c_str(), head.length());
      memcpy(bodyBuffer + head.length(), fb->buf, fb->len);
      memcpy(bodyBuffer + head.length() + fb->len, tail.c_str(), tail.length());
      
      int httpResponseCode = http.POST(bodyBuffer, length);
      
      if (httpResponseCode > 0) {
        String response = http.getString();
        Serial.print("HTTP Response code: ");
        Serial.println(httpResponseCode);
        
        // Check if inference session finalized
        StaticJsonDocument<1024> doc;
        DeserializationError error = deserializeJson(doc, response);
        if(!error) {
          const char* status = doc["status"];
          if(String(status) == "complete") {
             Serial.println(">>> INFERENCE COMPLETE <<<");
             const char* dName = doc["result"]["disease_name"];
             const char* sev = doc["result"]["severity"];
             Serial.printf("Disease: %s\nSeverity: %s\n", dName, sev);
          } else {
             Serial.println(status);
          }
        }
      } else {
        Serial.print("Error code: ");
        Serial.println(httpResponseCode);
      }
      free(bodyBuffer);
    } else {
      Serial.println("Memory allocation failed for HTTP body");
    }
    
    http.end();
    esp_camera_fb_return(fb);
    
    if(i < 4) delay(1000); // 1 sec between frames in burst
  }
  
  // Wait before next scan session
  delay(10000); // 10 seconds
}

void connectWiFi() {
  Serial.print("Connecting to WiFi");
  WiFi.begin(ssid, password);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWiFi connected.");
}

void initCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sscb_sda = SIOD_GPIO_NUM;
  config.pin_sscb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;

  config.frame_size = FRAMESIZE_VGA;
  config.jpeg_quality = 12;
  config.fb_count = 1;

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Camera init failed with error 0x%x", err);
    return;
  }
  Serial.println("Camera successfully initialized.");
}
