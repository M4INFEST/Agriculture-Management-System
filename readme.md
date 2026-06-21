# 🌾 Agriculture Management System

> **An AI-Powered Smart Agriculture Platform for Precision Farming, Crop Disease Detection, IoT Automation, and Intelligent Pesticide Spraying.**

![Python](https://img.shields.io/badge/Python-3.11-blue)
![Flask](https://img.shields.io/badge/Flask-Backend-green)
![FastAPI](https://img.shields.io/badge/FastAPI-API-teal)
![YOLOv8](https://img.shields.io/badge/YOLOv8-Computer%20Vision-red)
![PyTorch](https://img.shields.io/badge/PyTorch-Deep%20Learning-orange)
![OpenCV](https://img.shields.io/badge/OpenCV-Image%20Processing-blue)
![Redis](https://img.shields.io/badge/Redis-Pub/Sub-red)
![ESP32](https://img.shields.io/badge/ESP32-IoT-black)
![License](https://img.shields.io/badge/License-MIT-green)

---

# 📖 Overview

Agriculture Management System is a production-ready AI-powered smart farming platform designed to improve crop monitoring, disease detection, and pesticide management using Artificial Intelligence, Computer Vision, IoT, and Edge Computing.

The system integrates intelligent camera-based disease detection, real-time telemetry, automated pesticide dispensing, multilingual farmer assistance, and cloud-based AI inference to provide a complete precision agriculture solution.

It is designed with a distributed Edge-to-Cloud architecture capable of processing live video streams, detecting crop diseases, monitoring field conditions, and controlling agricultural hardware in real time.

---

# 🚀 Key Features

## 🌿 AI Crop Disease Detection

* Real-time disease detection using YOLOv8
* Leaf disease classification
* Pest detection
* High-speed AI inference
* Image preprocessing with OpenCV

---

## 📷 Computer Vision

* ESP32-CAM integration
* Drone image support
* Webcam support
* Live object detection
* Bounding box visualization

---

## ☁️ Edge + Cloud Architecture

* Local AI inference
* Cloud-based classification
* Redis Pub/Sub communication
* WebSocket streaming
* REST API communication

---

## 🤖 Smart Pesticide Automation

* Automatic dosage calculation
* Walking speed estimation
* Plant spacing analysis
* Flow control
* Smart dispensing system
* Solenoid valve control

---

## 🌦 Environmental Monitoring

* Weather monitoring
* Wind safety checks
* Rain detection
* Temperature monitoring
* Pressure monitoring

---

## 📍 Smart Safety System

* GPS Geofencing
* Emergency Stop
* Battery Monitoring
* AI PPE Detection
* Safety Interlocks
* Spray Permission Validation

---

## 🔐 Security

* SHA-256 Audit Logging
* Tamper-Proof Records
* Blockchain-style Log Verification
* Secure Event History

---

## 🌐 Dashboard Features

* Live Camera Feed
* Disease Detection Overlay
* Battery Status
* Pump Status
* Flow Rate
* Pressure
* Walking Speed
* GPS Status
* Safety Indicators
* Emergency Alerts

---

# 🛠 Technology Stack

## Frontend

* HTML5
* CSS3
* JavaScript

## Backend

* Python
* Flask
* FastAPI

## AI & Machine Learning

* YOLOv8
* PyTorch
* OpenCV
* NumPy

## Database & Communication

* Redis
* REST APIs
* WebSockets

## Hardware

* ESP32-CAM
* Raspberry Pi
* Ultrasonic Sensors
* Flow Sensors
* Pressure Sensors
* Weight Sensors
* Solenoid Valves

---

# 🏗 System Architecture

```text
ESP32-CAM / Drone
        │
        ▼
 Local Edge AI Node
        │
        ▼
 Redis Pub/Sub
        │
        ▼
 Cloud AI Server
        │
        ▼
 Agriculture Management Dashboard
        │
        ▼
 Automated Sprayer & IoT Devices
```

---

# 📁 Project Structure

```text
Agriculture-Management-System/

├── backend/
├── frontend/
├── cloud_node/
├── local_node/
├── LeafDiseaseAI/
├── esp32_firmware/
├── models/
├── datasets/
├── static/
├── templates/
├── start_servers.ps1
├── requirements.txt
└── README.md
```

---

# ▶️ Installation

## Clone Repository

```bash
git clone https://github.com/M4INFEST/Agriculture-Management-System.git
```

## Navigate

```bash
cd Agriculture-Management-System
```

## Install Dependencies

```bash
pip install -r requirements.txt
```

## Run the Project

```powershell
.\start_servers.ps1
```

---

# 🌱 Applications

* Precision Farming
* Smart Agriculture
* Crop Disease Detection
* Pest Monitoring
* Automated Spraying
* Agricultural IoT
* AI-Based Farming
* Precision Crop Monitoring

---

# 📈 Future Improvements

* Mobile Application
* AI Yield Prediction
* Weather Forecast Integration
* Satellite Image Analysis
* Fertilizer Recommendation Engine
* Farmer Analytics Dashboard
* Multi-language Support Expansion

---

# 👨‍💻 Developer

**Mohammed Anvar**

**B.Tech – Information Technology**

Passionate about Artificial Intelligence, Computer Vision, IoT, Full-Stack Development, and Smart Agriculture Solutions.

---

## ⭐ Support

If you found this project useful, consider giving it a **⭐ Star** on GitHub.
