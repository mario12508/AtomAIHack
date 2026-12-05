"""Audit the V7.1 manifest and export a reproducible 200-image review set."""

import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageOps

from evaluate_fruit import CLASSES, select_manifest_split, source_keys


def annotation_kind(row):
    origin = row["annotation_origin"].casefold()
    if row["source"] in {"own-photos", "own-video"}:
        return "team_capture"
    if origin.startswith("manual") or "new_visual" in origin:
        return "team_labels"
    if "verified_background" in origin or "source_box_visually_checked" in origin:
        return "team_review"
    return "upstream_labels"


def is_positive(row):
    return any(int(row[name]) for name in CLASSES)


def summarize(rows):
    return {
        "images": len(rows),
        "positive": sum(map(is_positive, rows)),
        "background": sum(not is_positive(row) for row in rows),
        "boxes": {name: sum(int(row[name]) for row in rows) for name in CLASSES},
        "annotation": dict(Counter(map(annotation_kind, rows))),
    }


def perceptual_hash(payload):
    with Image.open(io.BytesIO(payload)) as image:
        thumbnail = ImageOps.exif_transpose(image).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        pixels = thumbnail.get_flattened_data()
    return sum((pixels[y * 9 + x] > pixels[y * 9 + x + 1]) << (y * 8 + x) for y in range(8) for x in range(8))


def select_review_set(rows, archive):
    test_pairs, excluded = select_manifest_split(rows, "test")
    test_names = {image for image, _ in test_pairs}
    selected = []
    used_origins = set()
    group_hashes = defaultdict(list)
    priority = {"team_capture": 0, "team_labels": 1, "team_review": 2, "upstream_labels": 3}

    for split, positive_limit, background_limit, class_minimum in [("train", 120, 30, 40), ("test", 40, 10, 20)]:
        available = [row for row in rows if row["split"] == split
                     and (split == "train" or row["image"] in test_names)]
        boxes = Counter()
        for positive, limit in ((True, positive_limit), (False, background_limit)):
            pool = [row for row in available if is_positive(row) == positive]
            while limit and pool:
                def rank(row):
                    # Meet class quotas before favoring the team's annotations and diverse scenes.
                    coverage = sum(min(max(0, class_minimum - boxes[name]), int(row[name]), 3) for name in CLASSES)
                    return (-coverage, priority[annotation_kind(row)], len(group_hashes[row["group"]]), row["image"])

                row = min(pool, key=rank)
                pool.remove(row)
                origins = {key for key in source_keys(row) if key[0] != "group"}
                if origins & used_origins:
                    continue
                fingerprint = perceptual_hash(archive.read(row["image"]))
                if row["group"] and any((fingerprint ^ existing).bit_count() <= 5 for existing in group_hashes[row["group"]]):
                    continue
                group_hashes[row["group"]].append(fingerprint)
                used_origins.update(origins)
                boxes.update({name: int(row[name]) for name in CLASSES})
                selected.append(row)
                limit -= 1
            if limit:
                raise ValueError(f"Not enough distinct {split} images to build the review set")
        if any(boxes[name] < class_minimum for name in CLASSES):
            raise ValueError(f"The selected {split} subset does not meet the box-count target")
    train_groups = {row["group"] for row in selected if row["split"] == "train" and row["group"]}
    test_groups = {row["group"] for row in selected if row["split"] == "test" and row["group"]}
    if train_groups & test_groups:
        raise ValueError("Training and holdout review groups overlap")
    return selected, excluded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path, help="original V7.1 YOLO archive, containing sources.csv")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="JSON report")
    parser.add_argument("--bundle", type=Path, help="optional review ZIP with images, labels and attributions")
    args = parser.parse_args()
    with ZipFile(args.dataset) as archive:
        with archive.open("sources.csv") as sources:
            rows = list(csv.DictReader(io.TextIOWrapper(sources, encoding="utf-8-sig")))
        selected, excluded = select_review_set(rows, archive)
        fields = [*rows[0], "annotation_kind"]
        with args.manifest.open("w", encoding="utf-8", newline="") as manifest:
            writer = csv.DictWriter(manifest, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows({**row, "annotation_kind": annotation_kind(row)} for row in selected)
        if args.bundle:
            with ZipFile(args.bundle, "w", ZIP_DEFLATED) as bundle:
                config = json.loads(archive.read("data.yaml"))
                config.pop("val", None)
                bundle.writestr("data.yaml", json.dumps(config, indent=2) + "\n")
                bundle.write(args.manifest, "sources.csv")
                bundle.writestr(
                    "README.txt",
                    "FruitLens V7.1. Контрольная подборка из 200 фото.\n"
                    "images/train и labels/train содержат 150 кадров, вошедших в обучение.\n"
                    "images/test и labels/test содержат 50 отложенных кадров.\n"
                    "В sources.csv указаны авторы фотографий, лицензии и происхождение разметки.\n"
                    "Для проверки готовых весов используется ml/tools/evaluate_fruit.py с --split test.\n",
                )
                for row in selected:
                    for field in ("image", "label"):
                        bundle.writestr(row[field], archive.read(row[field]))
    report = {
        "full_archive": {split: summarize([row for row in rows if row["split"] == split]) for split in ("train", "val", "test")},
        "review_set": {split: summarize([row for row in selected if row["split"] == split]) for split in ("train", "test")},
        "review_total": summarize(selected),
        "own_capture_full_archive": summarize([row for row in rows if row["source"] in {"own-photos", "own-video"}]),
        "team_origin_review_set": summarize([row for row in selected if annotation_kind(row) != "upstream_labels"]),
        "excluded_test_origins": excluded,
    }
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Archive: {len(rows)} images. Review set: {len(selected)} images. See {args.output}.")


if __name__ == "__main__":
    main()
