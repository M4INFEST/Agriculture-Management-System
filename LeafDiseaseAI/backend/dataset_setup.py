import os
import shutil
from PIL import Image, ImageDraw
import json
import yaml

def create_dummy_image(path, label_text, color):
    img = Image.new('RGB', (640, 640), color=color)
    d = ImageDraw.Draw(img)
    d.text((320, 320), label_text, fill=(255, 255, 255))
    img.save(path)

def setup_classification_dataset(base_dir):
    """Creates a dummy ImageFolder dataset for PyTorch Classification."""
    classes = ["powdery_mildew", "leaf_rust", "bacterial_blight", "healthy"]
    colors = [(200, 100, 100), (150, 50, 50), (100, 150, 100), (50, 200, 50)]
    
    for split in ["train", "val"]:
        for idx, cls in enumerate(classes):
            dir_path = os.path.join(base_dir, split, cls)
            os.makedirs(dir_path, exist_ok=True)
            # Create 5 dummy images per class per split
            for i in range(5):
                img_path = os.path.join(dir_path, f"{cls}_{i}.jpg")
                create_dummy_image(img_path, f"{split} {cls}", colors[idx])

def setup_detection_dataset(base_dir):
    """Creates a dummy YOLO dataset for object detection."""
    # YOLO requires images/train, labels/train, images/val, labels/val
    for split in ["train", "val"]:
        os.makedirs(os.path.join(base_dir, "images", split), exist_ok=True)
        os.makedirs(os.path.join(base_dir, "labels", split), exist_ok=True)
        
        # Create 10 dummy images
        for i in range(10):
            img_path = os.path.join(base_dir, "images", split, f"leaf_{i}.jpg")
            lbl_path = os.path.join(base_dir, "labels", split, f"leaf_{i}.txt")
            
            create_dummy_image(img_path, f"{split} leaf {i}", (100, 150, 100))
            
            # Dummy label: class x_center y_center width height (normalized)
            # Class 0: leaf_with_disease
            with open(lbl_path, "w") as f:
                f.write("0 0.5 0.5 0.4 0.4\n")
                
    # Create the config.yaml required by Ultralytics
    yaml_path = os.path.join(base_dir, "dataset.yaml")
    config = {
        "path": os.path.abspath(base_dir),
        "train": "images/train",
        "val": "images/val",
        "names": {
            0: "leaf_with_disease"
        }
    }
    with open(yaml_path, "w") as f:
        yaml.dump(config, f, default_flow_style=False)

if __name__ == "__main__":
    print("Setting up dummy datasets for training...")
    base_data_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    
    cls_dir = os.path.join(base_data_dir, "classification_dataset")
    det_dir = os.path.join(base_data_dir, "detection_dataset")
    
    setup_classification_dataset(cls_dir)
    print(f"Classification dataset scaffold created at {cls_dir}")
    
    setup_detection_dataset(det_dir)
    print(f"Detection dataset scaffold created at {det_dir}")
    print("\nINSTRUCTIONS: Replace these dummy images with your actual labeled dataset to train a real model.")
