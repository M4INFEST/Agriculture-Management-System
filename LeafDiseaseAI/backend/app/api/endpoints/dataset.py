from fastapi import APIRouter, File, UploadFile, BackgroundTasks
from typing import Optional
import os
import shutil
import zipfile
import subprocess

router = APIRouter()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
CLASSIFICATION_DIR = os.path.join(BASE_DIR, "data", "classification_dataset")

def run_training_scripts():
    print("Background Task: Starting Classification Model Training...")
    train_class_script = os.path.join(BASE_DIR, "train_classifier.py")
    train_det_script = os.path.join(BASE_DIR, "train_detector.py")
    
    # Run the classification training
    if os.path.exists(train_class_script):
        subprocess.run(["python", train_class_script], check=False)
    
    print("Background Task: Starting Detection Model Training...")
    # Run the detection training
    if os.path.exists(train_det_script):
        subprocess.run(["python", train_det_script], check=False)

@router.post("/dataset/upload_and_train")
async def upload_and_train(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...)
):
    """
    Accepts a ZIP file containing the dataset (e.g., standard ImageFolder layout),
    extracts it to over-write the classification_dataset, and kicks off a background
    training task.
    """
    if not file.filename.endswith('.zip'):
        return {"status": "error", "message": "Only .zip files are supported"}
        
    temp_zip_path = os.path.join(BASE_DIR, "temp_upload.zip")
    
    # Save zip
    with open(temp_zip_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    # Extract to classification directory
    try:
        if os.path.exists(CLASSIFICATION_DIR):
            shutil.rmtree(CLASSIFICATION_DIR)
        os.makedirs(CLASSIFICATION_DIR, exist_ok=True)
        
        with zipfile.ZipFile(temp_zip_path, 'r') as zip_ref:
            zip_ref.extractall(CLASSIFICATION_DIR)
    finally:
        os.remove(temp_zip_path)
        
    # Trigger background training
    background_tasks.add_task(run_training_scripts)
    
    return {
        "status": "training_started",
        "message": "Dataset uploaded successfully. The AI models are now training in the background on the server."
    }
