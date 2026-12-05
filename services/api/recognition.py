import io
from collections import Counter
from typing import Annotated

import httpx2
from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, ValidationError

MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
MAX_IMAGE_SIDE = 1280
IMAGE_FORMATS = ["JPEG", "PNG", "WEBP"]

# USDA FoodData Central SR Legacy, per 100 g of edible raw fruit. Default
# weights are rounded medium-fruit portions, used when no weight is provided.
NUTRIENTS = ("kcal", "protein", "fat", "carbs")
FRUIT = {
    "apple": (180, (52, 0.26, 0.17, 13.81)),
    "banana": (120, (89, 1.09, 0.33, 22.84)),
    "pear": (180, (57, 0.36, 0.14, 15.23)),
    "orange": (130, (47, 0.94, 0.12, 11.75)),
}


class Detection(BaseModel):
    model_config = ConfigDict(strict=True)

    class_id: Annotated[int, Field(ge=0)]
    class_name: Annotated[str, Field(min_length=1, max_length=50)]
    confidence: Annotated[FiniteFloat, Field(ge=0, le=1)]
    bbox: Annotated[list[FiniteFloat], Field(min_length=4, max_length=4)]


class Inference(BaseModel):
    model_config = ConfigDict(strict=True)

    width: Annotated[int, Field(gt=0, le=MAX_IMAGE_SIDE)]
    height: Annotated[int, Field(gt=0, le=MAX_IMAGE_SIDE)]
    model: Annotated[str, Field(min_length=1, max_length=120)]
    detections: Annotated[list[Detection], Field(max_length=1000)]


def compress_image(source):
    try:
        with Image.open(source, formats=IMAGE_FORMATS) as original:
            if original.width * original.height > MAX_IMAGE_PIXELS:
                raise HTTPException(413, "Изображение должно содержать не более 25 Мп.")
            if getattr(original, "is_animated", False):
                raise HTTPException(422, "Выберите одно фото или кадр видео.")
            original.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)
            ImageOps.exif_transpose(original, in_place=True)
            image = original
            if "A" in image.getbands() or "transparency" in image.info:
                backdrop = Image.new("RGBA", image.size, "white")
                image = Image.alpha_composite(backdrop, image.convert("RGBA"))
            output = io.BytesIO()
            image.convert("RGB").save(output, "JPEG", quality=82, optimize=True)
            return output.getvalue(), image.width, image.height
    except Image.DecompressionBombError as error:
        raise HTTPException(413, "Изображение должно содержать не более 25 Мп.") from error
    except (OSError, ValueError, SyntaxError) as error:
        raise HTTPException(422, "Загрузите корректное изображение JPEG, PNG или WebP.") from error


def upload_filename(upload: UploadFile) -> str:
    filename = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    filename = "".join(character for character in filename if character.isprintable()).strip()
    return filename[:160] or "image.jpg"


def infer(vision: httpx2.Client, jpeg: bytes, width: int, height: int):
    try:
        result = vision.post("infer", files={"image": ("image.jpg", jpeg, "image/jpeg")})
        result.raise_for_status()
        output = Inference.model_validate_json(result.content)
        if (output.width, output.height) != (width, height):
            raise ValueError("Detector size differs from the submitted image")
    except httpx2.TimeoutException as error:
        raise HTTPException(504, "Распознавание заняло слишком много времени.") from error
    except (httpx2.HTTPError, ValidationError, ValueError) as error:
        raise HTTPException(502, "Сервис распознавания временно недоступен.") from error

    detections = []
    for detection in output.detections:
        if detection.class_name not in FRUIT:
            continue
        x1, y1, x2, y2 = detection.bbox
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(width, x2), min(height, y2)
        if x1 < x2 and y1 < y2:
            detections.append({**detection.model_dump(), "bbox": [x1, y1, x2, y2]})
    return output.model, detections


def default_servings(detections):
    counts = Counter(detection["class_name"] for detection in detections)
    return [
        make_serving(name, counts[name], default_weight * counts[name], dict(zip(NUTRIENTS, nutrients)))
        for name, (default_weight, nutrients) in FRUIT.items()
        if counts[name]
    ]


def make_serving(class_name, count, grams, per_100g):
    grams = round(grams, 2)
    return {
        "class_name": class_name,
        "count": count,
        "grams": grams,
        **{nutrient: round(grams * per_100g[nutrient] / 100, 2) for nutrient in NUTRIENTS},
        "per_100g": per_100g,
    }


def sum_totals(items):
    totals = dict.fromkeys(("grams", *NUTRIENTS), 0)
    for item in items:
        for key in totals:
            totals[key] += item[key]
    return {key: round(value, 2) for key, value in totals.items()}
