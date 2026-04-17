import requests
try:
    response = requests.post("http://127.0.0.1:5000/api/login", json={"username": "farmer1", "password": "test123", "mobile": "9876543210"})
    print("Status:", response.status_code)
    print("Body:", response.text)
except Exception as e:
    print("Error:", e)
