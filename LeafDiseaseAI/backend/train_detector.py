import os
from ultralytics import YOLO

# Configuration
DATASET_YAML = os.path.join(os.path.dirname(__file__), "..", "data", "detection_dataset", "dataset.yaml")
MODEL_SAVE_DIR = os.path.join(os.path.dirname(__file__), "app", "models")
EPOCHS = 5
IMG_SIZE = 640

def train_detector():
    print("Initializing YOLOv8 Nano model for fast edge detection...")
    
    # Load a pretrained YOLOv8 model
    model = YOLO("yolov8n.pt") 

    # Train the model on your custom dataset
    print(f"Training on dataset configuration: {DATASET_YAML}")
    results = model.train(
        data=DATASET_YAML,
        epochs=EPOCHS,
        imgsz=IMG_SIZE,
        project=MODEL_SAVE_DIR,
        name="leaf_detector"
    )
    
    print("Training complete! The best model weights will be located in:")
    best_wt_path = os.path.join(MODEL_SAVE_DIR, "leaf_detector", "weights", "best.pt")
    print(best_wt_path)
    
    # It will automatically save standard .pt weights that can be loaded in ai_pipeline.py

if __name__ == "__main__":
    if not os.path.exists(DATASET_YAML):
        print("Dataset YAML not found! Please run dataset_setup.py first.")
    else:
        train_detector()
