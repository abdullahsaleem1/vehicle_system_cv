# Plate OCR training data

`real/` holds plate crops cut by the plate detector from the training sources only:
`Pakistani License Number Plates Data` photos 49 onwards (photos 1-48 are the test set in
`ocr_integration/ground_truth.csv`), the `pakistan_license_dataset_YOLO` and `plate_detection/pakistani_finetune`
images, and the `lahore_ring_road` / `lahore_heavy_traffic` demo clips. The Chowk A/B clips and the slideshow are
never used for training: they are the video test set.

`real_labels.csv`: the registration on each crop (area letters + number, no year). Labels were proposed by the old
reader and every one was checked and corrected by eye by Claude ("claude-checked"); a human should spot-check them.

The rest of the training data is synthetic (`services/vision/tools/plate_synth.py`), generated at training time.
Train with `python services/vision/tools/train_plate_ocr.py`.
