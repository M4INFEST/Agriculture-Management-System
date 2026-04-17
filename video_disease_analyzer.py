import cv2
import numpy as np
from collections import Counter, defaultdict
import json
import time

class LeafDiseaseModelPipeline:
    """
    This is a placeholder for your actual AI models (YOLO, EfficientNet).
    Replace the logic in predict_frame with your actual model inference code.
    """
    def __init__(self):
        # Initialize your models here (loaded once to save time)
        # self.yolo_model = YOLO('yolov8_leaf_detector.pt')
        # self.classifier_model = load_model('efficientnet_disease.h5')
        print("Loaded AI Models (YOLO for detection, Classifier for disease, etc.)")

    def predict_frame(self, frame):
        """
        Executes prediction for a single frame.
        You MUST replace this mock implementation with your actual model inference logic.
        """
        # --- YOUR ACTUAL INFERENCE CODE GOES HERE ---
        # 1. boxes = self.yolo_model(frame)
        # 2. if leaf detected:
        # 3.     disease_class = self.classifier_model(leaf_crop)
        # 4.     severity = self.severity_model(disease_class)
        # -------------------------------------------
        
        # --- SIMULATED MOCK PREDICTION FOR DEMONSTRATION ---
        import random
        # Simulate that sometimes no leaf is clearly detected in the frame
        if random.random() < 0.2:
            return None 

        diseases = ["powdery_mildew", "rust", "healthy", "blight"]
        severities = ["mild", "moderate", "severe"]
        pests_map = {
            "powdery_mildew": ["aphids"],
            "rust": ["mites"],
            "blight": ["beetles"],
            "healthy": []
        }

        # Simulate getting a prediction from your models
        detected_disease = random.choices(diseases, weights=[0.5, 0.2, 0.1, 0.2])[0]
        confidence = round(random.uniform(0.70, 0.99), 2)
        
        if detected_disease == "healthy":
            severity = "none"
            severity_percent = 0
        else:
            severity = random.choice(severities)
            severity_percent = random.randint(10, 80)
            
        pests = pests_map.get(detected_disease, [])

        return {
            "disease": detected_disease,
            "confidence": confidence,
            "severity": severity,
            "severity_percent": severity_percent,
            "pests": pests
        }


class VideoAnalyzer:
    def __init__(self, model_pipeline, frame_skip=30):
        """
        Args:
            model_pipeline: The instantiated AI pipeline.
            frame_skip: Process 1 out of every `frame_skip` frames.
                        For a 30fps video, frame_skip=30 means 1 frame per second.
        """
        self.model = model_pipeline
        self.frame_skip = frame_skip

    def analyze_video(self, video_source):
        """
        Analyzes a video file or stream, extracting frames periodically.
        """
        print(f"Opening video source: {video_source}")
        cap = cv2.VideoCapture(video_source)
        
        if not cap.isOpened():
            raise ValueError(f"Error opening video source {video_source}")

        frame_count = 0
        processed_frames = 0
        frame_results = []

        while True:
            ret, frame = cap.read()
            if not ret:
                break # Video ended or stream disconnected

            # Only analyze 1 frame every 'frame_skip' frames
            if frame_count % self.frame_skip == 0:
                # OPTIONAL: Preprocess frame if necessary (e.g., resize)
                # target_size = (640, 640)
                # frame_resized = cv2.resize(frame, target_size)
                
                # Perform prediction on the extracted frame
                result = self.model.predict_frame(frame)
                
                if result is not None:
                    frame_results.append(result)
                
                processed_frames += 1

            frame_count += 1

        cap.release()
        print(f"Extracted and processed {processed_frames} frames out of {frame_count} total frames.")
        
        # Aggregate the results from all frames to make a highly accurate final prediction
        return self.aggregate_results(frame_results)

    def aggregate_results(self, frame_results):
        """
        Analyzes results from all extracted frames to determine the final, most reliable prediction.
        """
        if not frame_results:
            return {"error": "No leaves detected or video was empty."}

        # 1. Setup aggregation structures
        disease_counts = Counter()
        disease_confidences = defaultdict(list)
        severity_percents = defaultdict(list)
        pests_set = set()

        # 2. Tally up the predictions from all frames
        for res in frame_results:
            d = res["disease"]
            disease_counts[d] += 1
            disease_confidences[d].append(res["confidence"])
            if d != "healthy":
                severity_percents[d].append(res["severity_percent"])
            
            for p in res.get("pests", []):
                pests_set.add(p)

        # 3. Determine the Final Disease using Majority Voting across all frames
        final_disease = disease_counts.most_common(1)[0][0]

        # 4. Calculate Average Confidence for the winning disease
        avg_confidence = sum(disease_confidences[final_disease]) / len(disease_confidences[final_disease])

        # 5. Calculate Average Severity across all frames that detected the winning disease
        final_severity_percent = 0
        final_severity_str = "none"
        if final_disease != "healthy" and severity_percents[final_disease]:
            final_severity_percent = int(sum(severity_percents[final_disease]) / len(severity_percents[final_disease]))
            
            if final_severity_percent < 25:
                final_severity_str = "mild"
            elif final_severity_percent < 60:
                final_severity_str = "moderate"
            else:
                final_severity_str = "severe"

        # 6. Construct the final consolidated report
        final_result = {
            "status": "success",
            "total_frames_with_detections": len(frame_results),
            "final_prediction": {
                "disease": final_disease,
                "confidence": round(avg_confidence, 2),
                "severity": final_severity_str,
                "severity_percent": final_severity_percent,
                "pests": list(pests_set), # All unique pests found across frames
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            },
            "raw_frame_distribution": dict(disease_counts) # To see how many frames voted for each disease
        }

        return final_result

if __name__ == "__main__":
    # --- Example Usage ---
    
    # 1. Initialize your model pipeline (Loads weights into memory)
    ai_pipeline = LeafDiseaseModelPipeline()
    
    # 2. Initialize the video analyzer
    #    frame_skip=30 means we extract and analyze 1 frame roughly every second (assuming 30fps)
    video_analyzer = VideoAnalyzer(model_pipeline=ai_pipeline, frame_skip=30)
    
    # 3. Define the video source. 
    #   - For a local video: "path/to/video.mp4"
    #   - For ESP32 Stream: "http://<esp32-ip>:81/stream"
    #   - For ESP32 saved file sent to server: "path/to/received_video.avi"
    # video_source = "http://192.168.1.100:81/stream"
    # final_report = video_analyzer.analyze_video(video_source)
    # print(json.dumps(final_report, indent=4))
    
    print("-" * 50)
    print("Simulating a video stream. Pretending we extracted 45 frames...")
    
    # Generating dummy results to simulate what happens after `analyze_video()` extracts frames
    dummy_frame_results = []
    for _ in range(45):
        prediction = ai_pipeline.predict_frame(None)
        if prediction is not None:
             dummy_frame_results.append(prediction)
    
    # Run the aggregation logic
    report = video_analyzer.aggregate_results(dummy_frame_results)
    print("\nFINAL CONSOLIDATED REPORT:")
    print(json.dumps(report, indent=4))
