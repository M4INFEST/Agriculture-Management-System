from fastapi.testclient import TestClient
from app.main import app
import io
from PIL import Image

client = TestClient(app)

def test_multi_frame_burst():
    session_id = "test_session_123"
    device_id = "esp32_cam_01"
    
    # Create a dummy image in memory
    img = Image.new('RGB', (640, 640), color = 'green')
    img_byte_arr = io.BytesIO()
    img.save(img_byte_arr, format='JPEG')
    
    final_result = None
    
    # Simulate ESP32 sending up to 20 frames (break when session completes)
    for i in range(20):
        img_byte_arr.seek(0)
        response = client.post(
            "/api/v1/frames/submit",
            data={
                "device_id": device_id,
                "session_id": session_id,
                "frame_index": i
            },
            files={"file": ("dummy.jpg", img_byte_arr.read(), "image/jpeg")}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        if data["status"] == "complete":
            final_result = data["result"]
            print(f"Frame {i}: Session Complete! Result: {final_result}")
            break
        else:
            print(f"Frame {i}: Status -> {data['status']}")
            
    assert final_result is not None
    assert "disease_name" in final_result
    assert "severity" in final_result
    assert "recommendation" in final_result

if __name__ == "__main__":
    test_multi_frame_burst()
