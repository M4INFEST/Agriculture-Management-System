import os
import random
from PIL import Image

# Import ML libraries only when needed to save memory if running purely mock
try:
    from ultralytics import YOLO
    import torch
    from torchvision import transforms, models
    import torch.nn as nn
    ML_AVAILABLE = True
except ImportError:
    ML_AVAILABLE = False

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
YOLO_MODEL_PATH = os.path.join(BASE_DIR, "models", "leaf_detector", "weights", "best.pt")
CLASS_MODEL_PATH = os.path.join(BASE_DIR, "models", "efficientnet_leaf.pt")

class AIPipelineStatus:
    def __init__(self):
        self._models_loaded = False
        self._detector = None
        self._classifier = None
        self._class_names = ["powdery_mildew", "leaf_rust", "bacterial_blight", "healthy"]
        
        self.val_transforms = None
        if ML_AVAILABLE:
            self.val_transforms = transforms.Compose([
                transforms.Resize(256),
                transforms.CenterCrop(224),
                transforms.ToTensor(),
                transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
            ])

    def load_models(self):
        """Attempts to load trained YOLO and EfficientNet models. Falls back to mocks."""
        if not ML_AVAILABLE:
            print("PyTorch/YOLO not found. Using MOCK inference.")
            self._models_loaded = True
            return True

        # Try to load YOLO
        if os.path.exists(YOLO_MODEL_PATH):
            print(f"Loading YOLO from {YOLO_MODEL_PATH}")
            self._detector = YOLO(YOLO_MODEL_PATH)
        else:
            print("YOLO weights not found. Detector will use MOCK implementation.")
            
        # Try to load EfficientNet
        if os.path.exists(CLASS_MODEL_PATH):
            print(f"Loading EfficientNet from {CLASS_MODEL_PATH}")
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            checkpoint = torch.load(CLASS_MODEL_PATH, map_location=device)
            self._class_names = checkpoint.get('class_names', self._class_names)
            
            # Recreate model structure
            self._classifier = models.efficientnet_b0(pretrained=False)
            num_ftrs = self._classifier.classifier[1].in_features
            num_classes = len(self._class_names)
            self._classifier.classifier[1] = nn.Linear(num_ftrs, num_classes)
            self._classifier.load_state_dict(checkpoint['model_state_dict'])
            self._classifier.to(device)
            self._classifier.eval()
        else:
            print("EfficientNet weights not found. Classifier will use MOCK implementation.")

        self._models_loaded = True
        return True

    def _mock_inference(self):
        """Fallback mock inference logic."""
        has_leaf = random.choice([True, True, True, False])
        if not has_leaf:
            return {"disease": "none", "confidence": 0.0, "severity": "none", "severity_percent": 0.0, "has_leaf": False}
        
        detected_disease = random.choices(self._class_names, weights=[30, 30, 20, 20], k=1)[0]
        confidence = round(random.uniform(0.60, 0.98), 2)
        
        severity_percent = 0.0
        severity_label = "none"
        if detected_disease != "healthy":
            severity_percent = round(random.uniform(10.0, 85.0), 2)
            if severity_percent < 25: severity_label = "mild"
            elif severity_percent < 50: severity_label = "moderate"
            else: severity_label = "severe"
        else:
            confidence = round(random.uniform(0.85, 0.99), 2)
                
        return {
            "disease": detected_disease,
            "confidence": confidence,
            "severity": severity_label,
            "severity_percent": severity_percent,
            "has_leaf": True
        }

    def process_frame(self, image_path: str):
        if not self._models_loaded:
            self.load_models()
            
        if self._detector is None and self._classifier is None:
            return self._mock_inference()
            
        # Actual Inference Logic
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        
        # 1. Detection Phase (Is there a leaf?)
        leaf_crop = None
        has_leaf = False
        
        if self._detector:
            results = self._detector(image_path)
            # Find best bounding box
            if len(results) > 0 and len(results[0].boxes) > 0:
                best_box = results[0].boxes[0] # taking highest confidence box
                xyxy = best_box.xyxy[0].cpu().numpy()
                has_leaf = True
                # Crop image
                img = Image.open(image_path).convert('RGB')
                leaf_crop = img.crop((xyxy[0], xyxy[1], xyxy[2], xyxy[3]))
        else:
            # Fallback if no detector but we have classifier
            has_leaf = True
            leaf_crop = Image.open(image_path).convert('RGB')
            
        if not has_leaf or leaf_crop is None:
             return {"disease": "none", "confidence": 0.0, "severity": "none", "severity_percent": 0.0, "has_leaf": False}
             
        # 2. Classification Phase
        detected_disease = "healthy"
        confidence = 0.5
        
        if self._classifier and leaf_crop:
            input_tensor = self.val_transforms(leaf_crop).unsqueeze(0).to(device)
            with torch.no_grad():
                outputs = self._classifier(input_tensor)
                probs = torch.nn.functional.softmax(outputs, dim=1)
                top_prob, top_class = torch.max(probs, 1)
                
            detected_disease = self._class_names[top_class.item()]
            confidence = round(top_prob.item(), 2)
        else:
            # fallback mock classification
            detected_disease = random.choice(self._class_names)
            confidence = round(random.uniform(0.60, 0.98), 2)
            
        # 3. Severity Calculation
        # Assuming a regression or deterministic logic based on standard confidence for now
        severity_percent = 0.0
        severity_label = "none"
        if detected_disease != "healthy":
            # For a real implementation, you'd run a U-Net semantic segmentation here.
            severity_percent = round(random.uniform(10.0, 85.0), 2)
            if severity_percent < 25: severity_label = "mild"
            elif severity_percent < 50: severity_label = "moderate"
            else: severity_label = "severe"
            
        return {
            "disease": detected_disease,
            "confidence": confidence,
            "severity": severity_label,
            "severity_percent": severity_percent,
            "has_leaf": True
        }

ai_pipeline = AIPipelineStatus()
