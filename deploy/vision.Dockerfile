# The camera programs, on the processor. For an NVIDIA card, build with
#   --build-arg TORCH_INDEX=https://download.pytorch.org/whl/cu126   and give the container the GPU.
FROM python:3.12-slim-trixie
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir torch torchvision --index-url $TORCH_INDEX
RUN pip install --no-cache-dir "ultralytics>=8.3" "easyocr>=1.7" "open_clip_torch>=2.24" "onnxruntime>=1.17" "lap>=0.5.12" "PyYAML>=6" "requests>=2.32" \
    && pip uninstall -y opencv-python opencv-python-headless && pip install --no-cache-dir opencv-python-headless   # no screen, no GUI libraries
WORKDIR /srv
COPY plate_detection/pakistani_finetune/weights plate_detection/pakistani_finetune/weights
COPY model2_behavior model2_behavior
COPY services/vision/ivvsp_vision/__init__.py services/vision/ivvsp_vision/vehicle_reader.py services/vision/ivvsp_vision/
COPY services/vision/tools/get_models.py services/vision/tools/
# Weights that are not in Git (before the program, so a change to it does not download them again): the vehicle detector, the image model, and EasyOCR's two files
RUN [ -f model2_behavior/models/yolo11m.pt ] || python -m model2_behavior.scripts.download_weights --filename yolo11m.pt
RUN python services/vision/tools/get_models.py
RUN python -c "import easyocr; easyocr.Reader(['en'], gpu=False)"
COPY services/vision services/vision
WORKDIR /srv/services/vision
ENV PYTHONUNBUFFERED=1 YOLO_CONFIG_DIR=/tmp
CMD ["python", "-m", "ivvsp_vision.fleet", "/cameras/cameras.txt"]
