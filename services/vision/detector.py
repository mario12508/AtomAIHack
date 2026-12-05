import hashlib
import os
from pathlib import Path
from tempfile import gettempdir
from typing import Annotated, BinaryIO, Literal, TYPE_CHECKING

from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, ValidationError, model_validator

if TYPE_CHECKING:
    from ultralytics import YOLO


FRUIT_CLASSES = {0: "apple", 1: "banana", 2: "pear", 3: "orange"}
V7_TRAINING_CLASSES = {**FRUIT_CLASSES, 4: "potato", 5: "lemon", 6: "onion", 7: "tomato"}
V7_1_TRAINING_CLASSES = {**V7_TRAINING_CLASSES, 8: "mandarin"}
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
ImageSize = Annotated[int, Field(strict=True, ge=32, le=1536, multiple_of=32)]
Probability = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]


class PredictionOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    imgsz: ImageSize | Annotated[list[ImageSize], Field(min_length=2, max_length=2)]
    conf: Probability
    iou: Probability
    max_det: Annotated[int, Field(strict=True, ge=1, le=1000)]
    rect: bool = False
    agnostic_nms: bool = False
    half: Literal[False] = False
    classes: list[int] | None = None


class DetectorConfig(BaseModel):
    model: Annotated[str, Field(min_length=1, max_length=100)]
    classes: dict[int, str]
    model_classes: dict[int, str] | None = None
    sha256: Annotated[str, Field(pattern=r"^[a-fA-F0-9]{64}$")] | None = None
    predict_kwargs: PredictionOptions
    confidence_by_class: dict[int, Probability] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_classes(self):
        if self.classes != FRUIT_CLASSES:
            raise ValueError(f"classes must be {FRUIT_CLASSES}")
        if self.model_classes is not None and self.model_classes not in (
            FRUIT_CLASSES, {**FRUIT_CLASSES, 4: "potato"}, V7_TRAINING_CLASSES, V7_1_TRAINING_CLASSES,
        ):
            raise ValueError("model_classes must use the four-fruit, five-class, V7 or V7.1 export order")
        selected = self.predict_kwargs.classes
        if selected is not None and (len(selected) != len(self.classes) or set(selected) != set(self.classes)):
            raise ValueError("predict_kwargs.classes must contain all four public class IDs")
        if self.confidence_by_class.keys() - self.classes.keys():
            raise ValueError("confidence_by_class must use public class IDs")
        return self


class Detection(BaseModel):
    class_id: int
    class_name: str
    confidence: Probability
    bbox: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]


class InferenceResult(BaseModel):
    width: int
    height: int
    model: str
    detections: list[Detection]


class ImageInputError(ValueError):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def decode_image(stream: BinaryIO) -> Image.Image:
    try:
        with Image.open(stream, formats=("JPEG",)) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ImageInputError(413, "JPEG exceeds the 25 megapixel limit")
            return ImageOps.exif_transpose(image).convert("RGB")
    except Image.DecompressionBombError as error:
        raise ImageInputError(413, "JPEG exceeds the 25 megapixel limit") from error
    except (OSError, SyntaxError) as error:
        raise ImageInputError(422, "Unable to decode the JPEG image") from error


class Detector:
    def __init__(self, model: "YOLO", config: DetectorConfig):
        self.model = model
        self.config = config
        self.options = config.predict_kwargs.model_dump(exclude_none=True)
        self.options.setdefault("classes", sorted(config.classes))
        self.options["conf"] = min([config.predict_kwargs.conf, *config.confidence_by_class.values()])

    def predict_image(self, image: Image.Image, *, confidence: float | None = None) -> list[Detection]:
        options = self.options if confidence is None else {**self.options, "conf": confidence}
        result = self.model.predict(image, device="cpu", verbose=False, save=False, **options)[0]
        detections = []
        for x1, y1, x2, y2, score, label in result.boxes.data.tolist():
            class_id = int(label)
            class_name = self.config.classes.get(class_id)
            if class_name is None:
                continue
            detections.append(Detection(
                class_id=class_id,
                class_name=class_name,
                confidence=score,
                bbox=(x1, y1, x2, y2),
            ))
        return detections

    def infer(self, stream: BinaryIO) -> InferenceResult:
        with decode_image(stream) as image:
            width, height = image.size
            candidates = self.predict_image(image)

        thresholds = self.config.confidence_by_class
        default = self.config.predict_kwargs.conf
        detections = [item for item in candidates if item.confidence > thresholds.get(item.class_id, default)]
        return InferenceResult(width=width, height=height, model=self.config.model, detections=detections)


def load_detector(weights: Path, config_path: Path) -> Detector:
    if not weights.is_file() or weights.suffix.lower() != ".pt":
        raise RuntimeError(f"Model checkpoint missing or invalid at {weights}. Set MODEL_WEIGHTS to a local .pt file.")
    try:
        config = DetectorConfig.model_validate_json(config_path.read_bytes())
    except (OSError, ValidationError) as error:
        raise RuntimeError(f"Unable to read valid MODEL_CONFIG at {config_path}: {error}") from error
    if config.sha256 is not None:
        with weights.open("rb") as checkpoint:
            actual_hash = hashlib.file_digest(checkpoint, "sha256").hexdigest()
        if actual_hash != config.sha256.lower():
            raise RuntimeError(f"SHA-256 mismatch for {weights}; check that best.pt and inference.json are paired")

    try:
        threads = int(os.environ.get("TORCH_NUM_THREADS", "2"))
        if not 1 <= threads <= 32:
            raise ValueError
    except ValueError as error:
        raise RuntimeError("TORCH_NUM_THREADS must be an integer from 1 to 32") from error

    os.environ["YOLO_OFFLINE"] = "true"
    os.environ["YOLO_AUTOINSTALL"] = "false"
    os.environ.setdefault("YOLO_CONFIG_DIR", gettempdir())
    import cv2
    import torch
    from ultralytics import YOLO

    cv2.setNumThreads(1)
    torch.set_num_threads(threads)
    try:
        model = YOLO(str(weights.resolve()))
        if model.task != "detect":
            raise ValueError("checkpoint must be a YOLO object detector")
        if model.names != (config.model_classes or config.classes):
            raise ValueError(f"checkpoint class labels do not match inference.json: {model.names}")
    except Exception as error:
        raise RuntimeError(f"Unable to load local YOLO checkpoint {weights}: {error}") from error
    return Detector(model, config)
