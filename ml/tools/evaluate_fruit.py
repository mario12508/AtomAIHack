"""Export FruitLens predictions and evaluate a held-out YOLO detection split."""

import argparse
import csv
import hashlib
import io
import json
import math
import os
import platform
import sys
from collections import Counter
from contextlib import ExitStack, redirect_stdout
from pathlib import Path, PurePosixPath
from time import perf_counter
from urllib.parse import parse_qs, unquote, urlsplit
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
CLASSES = ("apple", "banana", "pear", "orange")
CATEGORY_IDS = {name: index for index, name in enumerate(CLASSES, start=1)}
MATCH_IOU = 0.50
AP_CONFIDENCE = 0.001


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--dataset", type=Path, help="YOLO dataset directory or ZIP with data.yaml at its root")
    source.add_argument("--images", type=Path, help="directory with photos for prediction without labels")
    parser.add_argument("--split", choices=("val", "test"), help="dataset split, defaults to test")
    parser.add_argument("--weights", type=Path, default=ROOT / "ml/models/current/best.pt")
    parser.add_argument("--config", type=Path, default=ROOT / "ml/models/current/inference.json")
    parser.add_argument("--output", type=Path, required=True, help="new or empty directory for results")
    parser.add_argument("--confidence", type=float, help="use one global confidence threshold instead of export defaults")
    parser.add_argument("--limit", type=int, help="limit the number of sorted images for a smoke run")
    args = parser.parse_args()
    if args.images and args.split:
        parser.error("--split requires --dataset")
    if args.confidence is not None and not 0 <= args.confidence <= 1:
        parser.error("--confidence must be between 0 and 1")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    return args


def relative_name(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name or path == PurePosixPath("."):
        raise ValueError(f"Expected a relative dataset path: {name}")
    return path.as_posix()


def source_keys(row):
    keys = {(field, row[field]) for field in ("sha256", "group") if row.get(field)}
    if row.get("source_dataset") and row.get("source_image"):
        keys.add(("dataset_image", row["source_dataset"], row["source_image"]))
    source = urlsplit(row.get("source_page") or "")
    path = unquote(source.path)
    if source.hostname == "commons.wikimedia.org" and path.startswith("/wiki/File:"):
        keys.add(("commons_file", path.replace(" ", "_")))
    if source.hostname in {"flickr.com", "www.flickr.com"}:
        parts = path.strip("/").split("/")
        image_id = parts[2] if len(parts) >= 3 and parts[0] == "photos" else parse_qs(source.query).get("id", [""])[0]
        if image_id.isdigit():
            keys.add(("flickr_photo", image_id))
    return keys


def select_manifest_split(manifest, split):
    earlier = {"train", "val"} if split == "test" else {"train"}
    used = {key for row in manifest if row["split"] in earlier for key in source_keys(row)}
    pairs, excluded = [], []
    for row in manifest:
        if row["split"] != split:
            continue
        image = relative_name(row["image"])
        overlap_keys = source_keys(row) & used
        if overlap_keys:
            excluded.append({"image": image, "reasons": sorted({key[0] for key in overlap_keys})})
        else:
            pairs.append((image, relative_name(row["label"])))
    return pairs, sorted(excluded, key=lambda row: row["image"])


def dataset_source(root, split, stack):
    import yaml

    if root.is_dir():
        names = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}

        def read(name):
            return (root / relative_name(name)).read_bytes()
    else:
        archive = stack.enter_context(ZipFile(root))
        names = {entry.filename for entry in archive.infolist() if not entry.is_dir()}
        read = archive.read

    config = yaml.safe_load(read("data.yaml"))
    mapping = config["names"]
    mapping = dict(enumerate(mapping)) if isinstance(mapping, list) else {int(k): v for k, v in mapping.items()}
    if not set(CLASSES) <= set(mapping.values()):
        raise ValueError("data.yaml must name all four target classes")

    excluded = []
    if "sources.csv" in names:
        manifest = list(csv.DictReader(io.StringIO(read("sources.csv").decode("utf-8-sig"), newline="")))
        pairs, excluded = select_manifest_split(manifest, split)
    else:
        prefix = relative_name(config[split]) + "/"
        if not prefix.startswith("images/"):
            raise ValueError("Without sources.csv, split images must be under images/")
        pairs = [(name, "labels/" + str(PurePosixPath(name[len("images/"):]).with_suffix(".txt")))
                 for name in names if name.startswith(prefix)
                 and PurePosixPath(name).suffix.lower() in IMAGE_SUFFIXES]
    if len({image for image, _ in pairs}) != len(pairs):
        raise ValueError(f"Duplicate image in {split}")
    for image, label in pairs:
        if image not in names or label not in names:
            raise ValueError(f"Missing image or label: {image} / {label}. Use an empty label file for a confirmed background.")
    return sorted(pairs), mapping, read, excluded


def photo_source(root):
    if not root.is_dir():
        raise ValueError(f"Image directory not found: {root}")
    images = sorted(path.relative_to(root).as_posix() for path in root.rglob("*")
                    if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES)
    return [(name, None) for name in images], {}, lambda name: (root / name).read_bytes()


def clamp_box(box, width, height):
    x1, y1, x2, y2 = box
    return min(width, max(0, x1)), min(height, max(0, y1)), min(width, max(0, x2)), min(height, max(0, y2))


def label_boxes(payload, mapping, width, height, path):
    boxes = []
    for number, line in enumerate(payload.decode("utf-8-sig").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            label, xc, yc, w, h = map(float, line.split())
            category = mapping[int(label)]
            if label != int(label) or not all(math.isfinite(v) for v in (xc, yc, w, h)):
                raise ValueError
            x1, y1, x2, y2 = xc - w / 2, yc - h / 2, xc + w / 2, yc + h / 2
            tolerance = 1e-5
            if not (-tolerance <= x1 < x2 <= 1 + tolerance and -tolerance <= y1 < y2 <= 1 + tolerance):
                raise ValueError
            box = clamp_box((x1 * width, y1 * height, x2 * width, y2 * height), width, height)
            if box[0] >= box[2] or box[1] >= box[3]:
                raise ValueError
        except (ValueError, KeyError, OverflowError) as error:
            raise ValueError(f"Invalid YOLO detection label {path}:{number}") from error
        if category in CATEGORY_IDS:
            boxes.append((category, box))
    return boxes


def xywh(box):
    x1, y1, x2, y2 = box
    return x1, y1, x2 - x1, y2 - y1


def coco_prediction(image_id, detection):
    return {"image_id": image_id, "category_id": CATEGORY_IDS[detection["class_name"]],
            "bbox": list(xywh(detection["bbox"])), "score": detection["confidence"]}


def normalize_predictions(items, width, height, resized_width, resized_height):
    xs, ys = width / resized_width, height / resized_height
    result = []
    for item in items:
        x1, y1, x2, y2 = item.bbox
        box = clamp_box((x1 * xs, y1 * ys, x2 * xs, y2 * ys), width, height)
        if box[0] < box[2] and box[1] < box[3]:
            result.append({"class_name": item.class_name, "confidence": item.confidence, "bbox": box})
    return result


def overlap(box_a, box_b):
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    common = max(0, min(ax2, bx2) - max(ax1, bx1)) * max(0, min(ay2, by2) - max(ay1, by1))
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - common
    return common / union if union else 0


def accumulate(stats, truth, detections):
    for name in CLASSES:
        targets = [box for category, box in truth if category == name]
        candidates = sorted((item for item in detections if item["class_name"] == name),
                            key=lambda item: -item["confidence"])
        matched = set()
        for item in candidates:
            best, index = max(((overlap(item["bbox"], box), i)
                               for i, box in enumerate(targets) if i not in matched), default=(0, -1))
            if best >= MATCH_IOU:
                matched.add(index)
        count = stats[name]
        count["tp"] += len(matched)
        count["fp"] += len(candidates) - len(matched)
        count["fn"] += len(targets) - len(matched)
        count["count_error"] += abs(len(candidates) - len(targets))


def summarize(stats, image_count, count_error, negative_images, false_positive_images):
    classes = {}
    for name, count in stats.items():
        tp, fp, fn = (count[key] for key in ("tp", "fp", "fn"))
        classes[name] = {
            "ground_truth": tp + fn, "tp": tp, "fp": fp, "fn": fn,
            "precision": tp / max(1, tp + fp), "recall": tp / max(1, tp + fn),
            "f1": 2 * tp / max(1, 2 * tp + fp + fn),
            "count_mae": count["count_error"] / image_count,
        }
    return {
        "classes": classes,
        "macro_f1": sum(row["f1"] for row in classes.values()) / len(CLASSES),
        "count_mae_macro": sum(row["count_mae"] for row in classes.values()) / len(CLASSES),
        "count_mae": count_error / image_count,
        "negative_images": negative_images, "negative_images_with_detection": false_positive_images,
    }


def average_precision(images, annotations, candidates):
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval

    categories = [{"id": number, "name": name} for name, number in CATEGORY_IDS.items()]
    with redirect_stdout(io.StringIO()):
        truth = COCO()
        truth.dataset = {"info": {}, "images": images, "categories": categories, "annotations": annotations}
        truth.createIndex()
        if candidates:
            predictions = truth.loadRes(candidates)
        else:
            predictions = COCO()
            predictions.dataset = {**truth.dataset, "annotations": []}
            predictions.createIndex()
        evaluation = COCOeval(truth, predictions, "bbox")
        evaluation.evaluate()
        evaluation.accumulate()
        evaluation.summarize()
    return {
        name: float(value) if value >= 0 else None
        for name, value in (("map50", evaluation.stats[1]), ("map50_95", evaluation.stats[0]))
    }


def run(args, pairs, mapping, read, excluded):
    sys.path[:0] = [str(ROOT / "services/vision"), str(ROOT / "services/api")]
    from PIL import Image
    from fastapi import HTTPException
    from detector import Detector, decode_image, load_detector
    from recognition import MAX_IMAGE_BYTES, compress_image

    detector = load_detector(args.weights, args.config)
    if args.confidence is not None:
        settings = detector.config
        options = settings.predict_kwargs.model_copy(update={"conf": args.confidence})
        settings = settings.model_copy(update={"predict_kwargs": options, "confidence_by_class": {}})
        detector = Detector(detector.model, settings)

    frames, predictions, annotations, ap_candidates = [], [], [], []
    stats = {name: Counter() for name in CLASSES}
    count_error = negative_images = false_positive_images = 0
    start = perf_counter()
    for image_id, (name, label) in enumerate(pairs, start=1):
        try:
            data = read(name)
            if len(data) > MAX_IMAGE_BYTES:
                raise ValueError(f"image exceeds the app upload limit of {MAX_IMAGE_BYTES} bytes")
            with Image.open(io.BytesIO(data)) as original:
                width, height = original.size
                if original.getexif().get(274) in (5, 6, 7, 8):
                    width, height = height, width
            jpeg, resized_width, resized_height = compress_image(io.BytesIO(data))
            output = detector.infer(io.BytesIO(jpeg))
            working = normalize_predictions(output.detections, width, height, resized_width, resized_height)
        except (OSError, ValueError, HTTPException) as error:
            raise ValueError(f"Unable to process {name}: {error}") from error
        frames.append({"id": image_id, "file_name": name, "width": width, "height": height,
                       "counts": {c: sum(item["class_name"] == c for item in working) for c in CLASSES},
                       "detections": working})
        predictions.extend(coco_prediction(image_id, item) for item in working)
        if label is not None:
            truth = label_boxes(read(label), mapping, width, height, label)
            accumulate(stats, truth, working)
            count_error += abs(len(working) - len(truth))
            negative_images += not truth
            false_positive_images += not truth and bool(working)
            for category, box in truth:
                x, y, w, h = xywh(box)
                annotations.append({"id": len(annotations) + 1, "image_id": image_id,
                                    "category_id": CATEGORY_IDS[category], "bbox": [x, y, w, h],
                                    "area": w * h, "iscrowd": 0})
            with decode_image(io.BytesIO(jpeg)) as image:
                candidates = detector.predict_image(image, confidence=AP_CONFIDENCE)
            ap_items = normalize_predictions(candidates, width, height, resized_width, resized_height)
            ap_candidates.extend(coco_prediction(image_id, item) for item in ap_items)
        if image_id % 25 == 0 or image_id == len(pairs):
            print(f"{image_id}/{len(pairs)} processed", flush=True)

    with args.weights.open("rb") as model_file:
        model_sha = hashlib.file_digest(model_file, "sha256").hexdigest()
    thresholds = {name: detector.config.confidence_by_class.get(i, detector.config.predict_kwargs.conf)
                  for i, name in detector.config.classes.items()}
    settings = {
        "model": detector.config.model, "weights_sha256": model_sha,
        "inference_config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
        "predict_kwargs": detector.options, "confidence_by_class": thresholds,
        "device": "cpu", "torch_threads": int(os.environ.get("TORCH_NUM_THREADS", "2")),
        "platform": platform.platform(),
        "preprocessing": "FruitLens API: longest edge up to 1280 px, EXIF transpose, RGB, JPEG quality 82",
        "dataset": str(args.dataset or args.images), "split": (args.split or "test") if args.dataset else None,
        "images": len(frames), "limited_run": args.limit is not None,
        "excluded_overlaps": excluded,
        "elapsed_seconds": round(perf_counter() - start, 3),
    }
    files = {
        "predictions.json": {"settings": settings, "bbox_format": "xyxy", "images": frames},
        "predictions.coco.json": predictions,
    }
    if args.dataset:
        images = [{key: row[key] for key in ("id", "file_name", "width", "height")} for row in frames]
        report = summarize(stats, len(frames), count_error, negative_images, false_positive_images)
        report.update(average_precision(images, annotations, ap_candidates))
        files["metrics.json"] = {
            "settings": settings, "matching_iou": MATCH_IOU, "ap_candidate_confidence": AP_CONFIDENCE, **report,
        }
    return files


def main():
    args = parse_args()
    if args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
        raise ValueError(f"Choose an empty output directory: {args.output}")
    with ExitStack() as stack:
        if args.dataset:
            pairs, mapping, read, excluded = dataset_source(args.dataset, args.split or "test", stack)
            if excluded:
                print(f"Excluded {len(excluded)} images that share an origin with an earlier split.")
        else:
            pairs, mapping, read = photo_source(args.images)
            excluded = []
        if not pairs:
            raise ValueError("No photos found")
        files = run(args, pairs[:args.limit], mapping, read, excluded)
    args.output.mkdir(parents=True, exist_ok=True)
    for filename, payload in files.items():
        with (args.output / filename).open("x", encoding="utf-8", newline="\n") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")
    print(f"Results: {args.output.resolve()}")


if __name__ == "__main__":
    main()
