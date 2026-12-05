"""Extend the verified V7 archive with attributed mandarin images and boxes."""

import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from PIL import Image, ImageOps

from build_fruit_hard_v7 import CLASSES as V7_CLASSES, SPLITS, text_rows


CLASSES = (*V7_CLASSES, "mandarin")
MANIFESTS = ("lvis-mandarin-selection.json", "commons-annotated.json", "metafruit-processed.json")


def prepare_photo(path):
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
        image.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
    sample = image.resize((48, 48), Image.Resampling.LANCZOS)
    pixels = sample.convert("L").resize((9, 8), Image.Resampling.LANCZOS).tobytes()
    fingerprint = sum((pixels[i] > pixels[i + 1]) << bit
                      for bit, i in enumerate(i for i in range(72) if i % 9 != 8))
    palette = sample.resize((10, 10), Image.Resampling.BOX).tobytes()
    encoded = io.BytesIO()
    image.save(encoded, "JPEG", quality=89)
    return encoded.getvalue(), image.size, (image.width / image.height, fingerprint, palette)


def near_duplicate(sample, previous):
    aspect, fingerprint, pixels = sample
    return any(abs(aspect / old_aspect - 1) < .02 and (fingerprint ^ old_key).bit_count() <= 4
               and sum(abs(a - b) for a, b in zip(pixels, old_pixels)) < 300 * 7
               for old_aspect, old_key, old_pixels in previous)


def prepare_labels(boxes):
    lines, counts = [], Counter()
    for label, x1, y1, x2, y2 in boxes:
        if label not in CLASSES or not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
            raise ValueError(f"Invalid extension bounding box {(label, x1, y1, x2, y2)}")
        box = ((x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1)
        lines.append(f"{CLASSES.index(label)} " + " ".join(f"{n:.8f}" for n in box))
        counts[label] += 1
    if not counts["mandarin"]:
        raise ValueError("An extension image must have at least one mandarin box")
    return "\n".join(lines) + "\n", counts


def dataset_summary(rows, skips):
    return {
        "images": len(rows),
        "splits": {split: sum(row["split"] == split for row in rows) for split in SPLITS},
        "sources": dict(Counter(row["source"] for row in rows)),
        "sources_by_split": {
            split: dict(Counter(row["source"] for row in rows if row["split"] == split))
            for split in SPLITS
        },
        "instances": {name: sum(int(row[name]) for row in rows) for name in CLASSES},
        "images_with_class": {name: sum(int(row[name]) > 0 for row in rows) for name in CLASSES},
        "mandarin_images_by_split": {
            split: sum(row["split"] == split and int(row["mandarin"]) > 0 for row in rows)
            for split in SPLITS
        },
        "skips": skips,
    }


def write_extension(original, output, additions, stage):
    configuration = json.loads(original.read("data.yaml"))
    if tuple(configuration["names"].values()) != V7_CLASSES:
        raise ValueError("The baseline must be the eight-class V7 dataset")
    rows = text_rows(original.read("sources.csv"))
    group_splits = {}
    hashes = set()
    for row in rows:
        previous = group_splits.setdefault(row["group"], row["split"])
        if previous != row["split"]:
            raise ValueError(f"Baseline group crosses splits: {row['group']}")
        row["mandarin"] = 0
        hashes.add(row["sha256"])
        output.writestr(row["image"], original.read(row["image"]), compress_type=ZIP_STORED)
        output.writestr(row["label"], original.read(row["label"]), compress_type=ZIP_DEFLATED)

    by_split = {name: index for index, name in enumerate(SPLITS)}
    seen_samples = []
    skips = Counter()
    initial_count = len(rows)
    for record in sorted(additions, key=lambda row: by_split[row["split"]]):
        photo = (stage / record["filename"]).resolve()
        if not photo.is_relative_to(stage) or not photo.is_file():
            raise FileNotFoundError(photo)
        payload, (width, height), image_signature = prepare_photo(photo)
        digest = hashlib.sha256(payload).hexdigest()
        if digest in hashes or near_duplicate(image_signature, seen_samples):
            skips["duplicate"] += 1
            continue
        split, group = record["split"], record["group"]
        if group_splits.setdefault(group, split) != split:
            skips["split_group_overlap"] += 1
            continue
        labels, counts = prepare_labels(record["boxes"])
        safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(record["id"]))[:65]
        stem = f"{record['source']}_{safe_name}_{digest[:9]}"
        row = {key: value for key, value in record.items() if key not in {"filename", "boxes", "id"}}
        row.update(image=f"images/{split}/{stem}.jpg", label=f"labels/{split}/{stem}.txt",
                   source_image=str(record["id"]), width=width, height=height, sha256=digest)
        row.update({name: counts[name] for name in CLASSES})
        output.writestr(row["image"], payload, compress_type=ZIP_STORED)
        output.writestr(row["label"], labels, compress_type=ZIP_DEFLATED)
        rows.append(row)
        hashes.add(digest)
        seen_samples.append(image_signature)

    summary = dataset_summary(rows, skips)
    if len(rows) == initial_count or not all(summary["mandarin_images_by_split"].values()):
        raise ValueError("Mandarin examples are required in train, val and test")
    summary["new_mandarin_images"] = len(rows) - initial_count
    fields = list(dict.fromkeys(key for row in rows for key in row))
    manifest = io.StringIO(newline="")
    writer = csv.DictWriter(manifest, fields)
    writer.writeheader()
    writer.writerows(rows)
    configuration["names"] = dict(enumerate(CLASSES))
    output.writestr("data.yaml", json.dumps(configuration, indent=2))
    output.writestr("sources.csv", manifest.getvalue(), compress_type=ZIP_DEFLATED)
    output.writestr("summary.json", json.dumps(summary, indent=2), compress_type=ZIP_DEFLATED)
    notes = """
## Дополнение V7.1

Мандарин получил ID 8 и используется как вспомогательный класс. Веб-приложение
выводит четыре фруктовых класса. Предыдущие рамки, ID и разбиение V7 сохранены.

Фотографии LVIS / COCO сохраняют лицензию оригинала. Аннотации LVIS доступны
под CC BY 4.0. Для Wikimedia Commons автор и лицензия указаны по каждому фото.
При отборе LVIS исключены изображения с конфликтующими рамками апельсина
и мандарина, иллюстрации и кадры с неоднозначным типом цитруса.
Для садовых кадров MetaFruit указана лицензия CC BY-NC 4.0 и ссылка на публикацию.
Садовые кадры MetaFruit входят в train. Добавлены отдельные фото мандаринов
в val и test. Каждый добавленный кадр содержит хотя бы одну рамку мандарина.
"""
    output.writestr("README.md", original.read("README.md").decode("utf-8") + notes)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    stage = args.stage.resolve()
    destination = args.output.resolve()
    if destination == args.base.resolve():
        raise ValueError("Write the new version to a separate archive")
    additions = []
    for name in MANIFESTS:
        asset = stage / name
        if asset.is_file():
            additions.extend(json.loads(asset.read_text(encoding="utf-8-sig")))
    partial = destination.with_name(f".{destination.name}.part")
    try:
        with ZipFile(args.base) as original, ZipFile(partial, "w", allowZip64=True) as output:
            summary = write_extension(original, output, additions, stage)
        with ZipFile(partial) as verified:
            if broken := verified.testzip():
                raise ValueError(f"Broken ZIP member {broken}")
        partial.replace(destination)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    except Exception:
        partial.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    main()
