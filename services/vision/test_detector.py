import hashlib
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
from torch import tensor

from detector import Detector, DetectorConfig, ImageInputError, load_detector


FRUIT_CLASSES = {0: "apple", 1: "banana", 2: "pear", 3: "orange"}


class FixtureModel:
    def predict(self, image, **options):
        self.size = image.size
        self.options = options
        rows = tensor([
            [2.0, 3.0, 20.0, 40.0, 0.875, 0],
            [2.0, 3.0, 20.0, 40.0, 0.750, 0],
            [2.0, 3.0, 20.0, 40.0, 0.500, 1],
            [2.0, 3.0, 20.0, 40.0, 0.875, 4],
        ])
        return [SimpleNamespace(boxes=SimpleNamespace(data=rows))]


class DetectorTest(unittest.TestCase):
    def test_inference_uses_oriented_pixels_and_filters_public_classes(self):
        config = DetectorConfig.model_validate({
            "model": "yolo11m",
            "classes": FRUIT_CLASSES,
            "model_classes": {**FRUIT_CLASSES, 4: "potato"},
            "confidence_by_class": {"0": 0.75},
            "predict_kwargs": {"imgsz": [640, 960], "max_det": 100, "conf": 0.4, "iou": 0.65},
        })
        model = FixtureModel()
        detector = Detector(model, config)
        image = Image.new("RGB", (50, 30))
        exif = image.getexif()
        exif[274] = 6
        stream = BytesIO()
        image.save(stream, format="JPEG", exif=exif)
        stream.seek(0)

        self.assertEqual(detector.infer(stream).model_dump(mode="json"), {
            "model": "yolo11m",
            "width": 30,
            "height": 50,
            "detections": [
                {"class_id": 0, "class_name": "apple", "confidence": 0.875, "bbox": [2, 3, 20, 40]},
                {"class_id": 1, "class_name": "banana", "confidence": 0.500, "bbox": [2, 3, 20, 40]},
            ],
        })
        self.assertEqual(model.size, (30, 50))
        self.assertEqual(model.options["classes"], [0, 1, 2, 3])
        self.assertEqual(model.options["imgsz"], [640, 960])
        self.assertEqual(model.options["max_det"], 100)
        self.assertEqual(model.options["iou"], 0.65)
        self.assertEqual(model.options["device"], "cpu")

    def test_invalid_upload_is_rejected_as_input_error(self):
        config = DetectorConfig.model_validate({
            "model": "YOLO11s",
            "classes": FRUIT_CLASSES,
            "predict_kwargs": {"imgsz": 640, "max_det": 100, "conf": 0.5, "iou": 0.65},
        })
        detector = Detector(FixtureModel(), config)

        with self.assertRaises(ImageInputError) as error:
            detector.infer(BytesIO(b"invalid image content"))

        self.assertEqual(error.exception.status_code, 422)

    def test_checksum_mismatch_is_rejected_before_loading_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            weights = Path(directory) / "best.pt"
            weights.write_bytes(b"wrong checkpoint")
            config = Path(directory) / "inference.json"
            config.write_text(json.dumps({
                "model": "YOLO11s",
                "classes": FRUIT_CLASSES,
                "sha256": hashlib.sha256(b"right checkpoint").hexdigest(),
                "predict_kwargs": {"imgsz": 640, "max_det": 100, "conf": 0.5, "iou": 0.65},
            }), encoding="utf-8")

            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                load_detector(weights, config)
