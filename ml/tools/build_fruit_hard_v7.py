"""Assemble the eight-class YOLO dataset from the staged, attributed sources."""

import argparse
import csv
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from contextlib import ExitStack
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parents[2]
CLASSES = ("apple", "banana", "pear", "orange", "potato", "lemon", "onion", "tomato")
SPLITS = ("test", "val", "train")
CC_BY_4 = "https://creativecommons.org/licenses/by/4.0/"
DFV_URL = "https://zenodo.org/records/22783222"
AGRI_URL = "https://zenodo.org/records/18904638"
OPEN_IMAGES_URL = "https://storage.googleapis.com/openimages/web/download_v7.html"
LVIS_URL = "https://www.lvisdataset.org/"
DFV_NAMES = (
    "apple", "apple", "avocado", "banana", "corn", "cucumber", "eggplant", "kiwi",
    "lemon", "mango", "orange", "pear", "pepper", "pomegranate", "potato", "tomato",
)
BASE_ARCHIVES = {
    "dfv16": "dfv16_fruit_v5_yolo.zip",
    "fruit-extra": "fruit_extra_yolo.zip",
    "fruit-v3": "fruit_v3_yolo.zip",
    "fruit-v4": "fruit_detection_v4_yolo.zip",
    "own-photos": "fruit_own_yolo.zip",
}


def yolo_boxes(text, mapping):
    boxes = []
    for line in text.splitlines():
        if not line.strip():
            continue
        token = line.split()
        if len(token) != 5:
            raise ValueError(f"Invalid YOLO detection row {line}")
        index, x, y, width, height = (int(token[0]), *map(float, token[1:]))
        if index < 0 or index >= len(mapping):
            raise ValueError(f"Class {index} is outside the source class map")
        name = mapping[index]
        if name not in CLASSES:
            continue
        bounds = clip_box(x - width / 2, y - height / 2, x + width / 2, y + height / 2)
        if bounds:
            boxes.append((name, *bounds))
    return boxes


def clip_box(left, top, right, bottom):
    left, top = max(0, left), max(0, top)
    right, bottom = min(1, right), min(1, bottom)
    if right > left and bottom > top:
        return left, top, right, bottom
    return None


def encode_yolo(boxes):
    rows = []
    for category, left, top, right, bottom in boxes:
        width, height = right - left, bottom - top
        dimensions = ((left + right) / 2, (top + bottom) / 2, width, height)
        rows.append(f"{CLASSES.index(category)} " + " ".join(f"{n:.8f}" for n in dimensions))
    return ("\n".join(rows) + "\n") if rows else ""


def folder_items(zip_file):
    return {name.replace("\\", "/").lstrip("./"): name for name in zip_file.namelist()
            if not name.endswith("/")}


def from_zip(zip_file, items, relative):
    candidates = [k for k in items if k == relative or k.endswith("/" + relative)]
    if len(candidates) != 1:
        raise ValueError(f"{zip_file.filename} has {len(candidates)} matches for {relative}")
    return zip_file.read(items[candidates[0]])


def text_rows(payload):
    return list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))))


def xml_boxes(payload):
    document = ET.fromstring(payload)
    width = float(document.findtext("size/width"))
    height = float(document.findtext("size/height"))
    rows = []
    for item in document.findall("object"):
        name = item.findtext("name", "").strip().lower()
        if name not in CLASSES[:4]:
            continue
        value = lambda field: float(item.findtext(f"bndbox/{field}"))
        bounds = clip_box(value("xmin") / width, value("ymin") / height,
                          value("xmax") / width, value("ymax") / height)
        if bounds:
            rows.append((name, *bounds))
    return rows


def provenance(source, author, url, license_name="CC BY 4.0", license_url=CC_BY_4,
               annotation="upstream bounding boxes, remapped to this project"):
    return {
        "source_dataset": source, "source_author": author, "source_page": url,
        "license": license_name, "license_url": license_url, "annotation_origin": annotation,
    }


class Dataset:
    def __init__(self, path):
        self.output = ZipFile(path, "w", allowZip64=True)
        self.rows = []
        self.signatures = []
        self.exact = set()
        self.skips = Counter()
        self.group_splits = {}

    def add(self, source, split, identifier, payload, boxes, meta, group=None, deduplicate=True):
        if split not in SPLITS:
            raise ValueError(split)
        group = group or f"{source}/{identifier}"
        if group in self.group_splits and self.group_splits[group] != split:
            self.skips["split_group_overlap"] += 1
            return
        with Image.open(io.BytesIO(payload)) as raw:
            image = ImageOps.exif_transpose(raw).convert("RGB")
            image.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        if not image.width or not image.height:
            raise ValueError(identifier)
        miniature = image.resize((48, 48), Image.Resampling.LANCZOS)
        pixel_hash = hashlib.sha256(miniature.tobytes()).hexdigest()
        if pixel_hash in self.exact:
            self.skips["exact_duplicate"] += 1
            return
        grey = miniature.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        pixels = grey.tobytes()
        signature = sum((pixels[i] > pixels[i + 1]) << n
                        for n, i in enumerate(i for i in range(72) if i % 9 != 8))
        mean_pixels = miniature.resize((10, 10), Image.Resampling.BOX).tobytes()
        ratio = image.width / image.height
        if deduplicate and any(
            abs(ratio / prior_ratio - 1) < .02 and (signature ^ prior_signature).bit_count() <= 3
            and sum(abs(a - b) for a, b in zip(mean_pixels, prior_pixels)) < 300 * 7
            for prior_ratio, prior_signature, prior_pixels in self.signatures
        ):
            self.skips["near_duplicate"] += 1
            return
        self.exact.add(pixel_hash)
        self.signatures.append((ratio, signature, mean_pixels))
        self.group_splits[group] = split
        safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", identifier)[:65]
        key = f"{source}_{safe_name}_{pixel_hash[:9]}"
        image_path = f"images/{split}/{key}.jpg"
        label_path = f"labels/{split}/{key}.txt"
        output = io.BytesIO()
        image.save(output, "JPEG", quality=89)
        data = output.getvalue()
        self.output.writestr(image_path, data, compress_type=ZIP_STORED)
        self.output.writestr(label_path, encode_yolo(boxes), compress_type=ZIP_DEFLATED)
        counts = Counter(box[0] for box in boxes)
        self.rows.append({
            "image": image_path, "label": label_path, "split": split, "source": source, "group": group,
            "source_image": identifier, **meta, "sha256": hashlib.sha256(data).hexdigest(),
            "width": image.width, "height": image.height,
            **{name: counts[name] for name in CLASSES},
        })

    def finish(self):
        summary = {
            "images": len(self.rows),
            "splits": {split: sum(row["split"] == split for row in self.rows) for split in SPLITS},
            "sources": dict(Counter(row["source"] for row in self.rows)),
            "sources_by_split": {
                split: dict(Counter(row["source"] for row in self.rows if row["split"] == split))
                for split in SPLITS
            },
            "instances": {name: sum(row[name] for row in self.rows) for name in CLASSES},
            "images_with_class": {name: sum(row[name] > 0 for row in self.rows) for name in CLASSES},
            "skips": self.skips,
        }
        fields = list(dict.fromkeys(key for row in self.rows for key in row))
        manifest = io.StringIO(newline="")
        writer = csv.DictWriter(manifest, fields)
        writer.writeheader()
        writer.writerows(self.rows)
        config = {**{split: f"images/{split}" for split in SPLITS}, "names": dict(enumerate(CLASSES))}
        self.output.writestr("data.yaml", json.dumps(config, indent=2))
        self.output.writestr("sources.csv", manifest.getvalue(), compress_type=ZIP_DEFLATED)
        self.output.writestr("summary.json", json.dumps(summary, indent=2), compress_type=ZIP_DEFLATED)
        self.output.writestr("README.md", (
            "# FruitLens · расширенная выборка V7\n\n"
            "Первые четыре класса выводятся пользователю. Картошка, лимон, лук "
            "и помидор используются как отдельные классы при обучении.\n\n"
            "В sources.csv указаны авторы, лицензии, исходные файлы и группы. "
            "Изображения приведены к JPEG с длинной стороной до 1280 пикселей. "
            "Рамки внешних источников переведены в нашу нумерацию классов.\n\n"
            "Кадры команды размечены вручную. Все кадры одной съёмки оставлены "
            "в train. Пустые файлы рамок соответствуют фоновым кадрам.\n\n"
            "DFV16 — Batool Abdulsatar Abdulghani, CC BY 4.0, "
            f"{DFV_URL}. Multi-Class Fruit and Vegetable Detection Dataset — "
            f"Mencía George Bayón и Lidia Sánchez González, CC BY 4.0, {AGRI_URL}. "
            "Ссылки на исходные проекты Roboflow перечислены в карточке этой публикации. "
            f"Для Open Images указано авторство каждого файла, {OPEN_IMAGES_URL}.\n\n"
            "Аугментация применяется при обучении. summary.json считает исходные "
            "кадры и фото без добавления аугментированных копий.\n"
        ))
        self.output.close()
        return summary


def search_file(roots, name):
    return next((root / name for root in roots if (root / name).is_file()), None)


def load_baseline(out, stage, cache):
    with ExitStack() as context:
        dataset_root = ROOT / "ml/datasets"
        opened = {
            source: context.enter_context(ZipFile(dataset_root / file))
            for source, file in BASE_ARCHIVES.items()
        }
        for source, file in (
            ("fruit-voc", "fruit-images-for-object-detection.zip"), ("pear640", "pear640.zip")
        ):
            opened[source] = context.enter_context(ZipFile(cache / "atom-fruit-train-qa" / file))
        trainer = context.enter_context(ZipFile(ROOT / "ml/models/archive/fruit_detector_own.zip"))
        baseline = text_rows(trainer.read("data_manifest.csv"))
        members = {source: folder_items(zip_file) for source, zip_file in opened.items()}
        meta = {}
        for source in BASE_ARCHIVES:
            zip_file = opened[source]
            meta[source] = {
                row["image"]: row
                for row in text_rows(from_zip(zip_file, members[source], "sources.csv"))
            }
        raw_dfv = (stage / "dfv-raw", cache / "atomai-fruit-v5/raw")
        by_split = {name: i for i, name in enumerate(SPLITS)}
        baseline.sort(key=lambda row: by_split[row["split"]])
        for r in baseline:
            source, split, relative = r["source"], r["split"], r["relative_path"]
            archive, items = opened[source], members[source]
            image = from_zip(archive, items, relative)
            label = str(PurePosixPath(relative).with_suffix(".txt")).replace("images/", "labels/", 1)
            info = meta.get(source, {}).get(relative, {})
            identifier = PurePosixPath(relative).stem
            options = {}
            if source == "fruit-voc":
                boxes = xml_boxes(from_zip(archive, items, str(PurePosixPath(relative).with_suffix(".xml"))))
                details = provenance("Fruit Images for Object Detection", "Muhammed Buyukkinaci",
                                     "https://www.kaggle.com/datasets/mbkinaci/fruit-images-for-object-detection",
                                     "CC0", "https://creativecommons.org/publicdomain/zero/1.0/")
            elif source == "pear640":
                boxes = yolo_boxes(from_zip(archive, items, label).decode("utf-8-sig"), ("pear",))
                details = provenance("Pear640", "Sergejs Kodors, Marks Sondors, Gunars Lacis, Ilmars Zarembo",
                                     "https://www.kaggle.com/datasets/projectlzp201910094/pear640")
            else:
                details = provenance(info.get("source_dataset", source),
                                     info.get("source_author") or info.get("author", ""),
                                     info.get("source_page") or info.get("source_url", ""),
                                     info.get("license", ""), info.get("license_url", ""),
                                     info.get("annotation_origin", "previous dataset annotations"))
                boxes = yolo_boxes(from_zip(archive, items, label).decode("utf-8-sig"), CLASSES)
                if source == "dfv16":
                    label_member = info["source_label_member"]
                    original = search_file(raw_dfv, label_member)
                    if original:
                        boxes = yolo_boxes(original.read_text(encoding="utf-8-sig"), DFV_NAMES)
                        details["annotation_origin"] = "original DFV16 boxes, restored lemon and tomato"
                    details["upstream_file"] = info["source_image_member"]
                    details["reference_set"] = info.get("reference_set", "")
                elif source == "own-photos":
                    details["source_author"] = "Команда AtomAIHack"
                    options["deduplicate"] = False
                    if identifier == "photo_6_2026-12-05_12-24-15":
                        boxes.append(("lemon", .188, .284, .447, .635))
                        details["annotation_origin"] += "; added lemon box in V7"
            out.add(source, split, identifier, image, boxes, details, r["group"], **options)


def extend_dfv(out, stage, cache):
    roots = (stage / "dfv-raw", cache / "atomai-fruit-v5/raw")
    for item in json.loads((stage / "dfv-selection.json").read_text(encoding="utf-8")):
        photo = search_file(roots, item["member"])
        label = search_file(roots, item["label"])
        if photo is None or label is None:
            out.skips["dfv16_download_missing"] += 1
            continue
        boxes = yolo_boxes(label.read_text(encoding="utf-8-sig"), DFV_NAMES)
        identifier = PurePosixPath(item["member"]).name.split(".rf.")[0]
        meta = provenance("Duhok-FruitVeg16 v1.0", "Batool Abdulsatar Abdulghani", DFV_URL)
        meta.update(upstream_file=item["member"], reference_set="expanded")
        out.add("dfv16-new", item["split"], identifier, photo.read_bytes(), boxes, meta,
                f"dfv16/{identifier.casefold()}")


def extend_open_images(out, stage):
    objects = json.loads((stage / "oi-selection.json").read_text(encoding="utf-8"))
    for item in objects:
        identifier = item["id"]
        photo = stage / "oi-images" / f"{identifier}.jpg"
        if not photo.is_file():
            out.skips["open_images_download_missing"] += 1
            continue
        raw = item["meta"]
        value = int(hashlib.sha256(identifier.encode()).hexdigest()[:8], 16) % 100
        split = "test" if value < 13 else "val" if value < 26 else "train"
        url = raw["License"]
        meta = provenance("Open Images", raw["Author"], raw["OriginalLandingURL"],
                          f"CC BY {url.rstrip('/').rsplit('/', 1)[-1]}", url)
        meta.update(upstream_file=raw["OriginalURL"], annotation_source=OPEN_IMAGES_URL,
                    annotation_license_url=CC_BY_4)
        boxes = [(name, *bounds) for name, bounds, _, _ in item["boxes"]]
        out.add("open-images", split, identifier, photo.read_bytes(), boxes, meta)


def extend_agriculture(out, stage):
    source = stage / "agri-selection.json"
    if not source.is_file():
        return
    for item in json.loads(source.read_text(encoding="utf-8")):
        photo = stage / "agri-raw" / item["image"]
        if not photo.is_file():
            out.skips["agriculture_download_missing"] += 1
            continue
        meta = provenance("Multi-Class Fruit and Vegetable Detection Dataset",
                          "Mencía George Bayón; Lidia Sánchez González (editor)", AGRI_URL)
        meta.update(upstream_file=item["image"],
                    annotation_source="https://universe.roboflow.com/vision-rzoan/datasettfg-2502/dataset/2")
        out.add("agriculture", item["split"], item["original"], photo.read_bytes(), item["boxes"], meta)


def extend_lvis(out, stage):
    manifest = stage / "lvis-selection.json"
    if not manifest.is_file():
        return
    for item in json.loads(manifest.read_text(encoding="utf-8")):
        photo = stage / "lvis-images" / f"{item['id']}.jpg"
        if not photo.is_file():
            out.skips["lvis_download_missing"] += 1
            continue
        meta = provenance("LVIS v1 / COCO", item["author"], item["flickr_url"],
                          "CC BY 2.0", "https://creativecommons.org/licenses/by/2.0/")
        meta.update(upstream_file=item["coco_url"], annotation_source=LVIS_URL,
                    annotation_license_url=CC_BY_4)
        out.add("lvis", item["split"], str(item["id"]), photo.read_bytes(), item["boxes"], meta)


def extend_commons_onions(out, stage):
    source = stage / "onion-commons-labels.json"
    if not source.is_file():
        return
    labels = json.loads(source.read_text(encoding="utf-8-sig"))
    photos = {row["id"]: row for row in json.loads(
        (stage / "onion-commons-selection.json").read_text(encoding="utf-8")
    )}
    for identifier, item in labels.items():
        row = photos[identifier]
        meta = provenance("Wikimedia Commons", row["author"], row["page"], row["license"],
                          row["license_url"], "manual bounding boxes added in V7")
        meta["upstream_file"] = row["title"]
        boxes = [("onion", *(point / 100 for point in box)) for box in item["boxes"]]
        photo = stage / "onion-commons" / f"{identifier}.jpg"
        out.add("commons-onion", item["split"], identifier, photo.read_bytes(), boxes, meta)


def extend_video(out, stage):
    labels = json.loads((stage / "manual-labels.json").read_text(encoding="utf-8-sig"))
    inventory = json.loads((stage / "video-inventory.json").read_text(encoding="utf-8"))
    frames = {row["name"]: row for clip in inventory.values() for row in clip}
    for stem, rows in labels.items():
        record = frames[stem]
        meta = provenance("FruitLens · видео команды", "Команда AtomAIHack", "",
                          "предоставлено командой", "", "кадр из видео, ручная разметка")
        meta.update(upstream_file=record["video"], time_seconds=record["time"])
        boxes = [(name, *(value / 100 for value in bounds)) for name, *bounds in rows]
        out.add("own-video", "train", stem, (stage / f"{stem}.jpg").read_bytes(), boxes, meta,
                "own-video/team-dec05-session", deduplicate=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    stage = args.stage.resolve()
    candidate = args.output.resolve()
    candidate.parent.mkdir(exist_ok=True, parents=True)
    temporary = candidate.with_name(f".{candidate.name}.part")
    dataset = Dataset(temporary)
    try:
        load_baseline(dataset, stage, stage.parent)
        extend_dfv(dataset, stage, stage.parent)
        extend_video(dataset, stage)
        extend_open_images(dataset, stage)
        extend_agriculture(dataset, stage)
        extend_lvis(dataset, stage)
        extend_commons_onions(dataset, stage)
        summary = dataset.finish()
        with ZipFile(temporary) as result:
            if corrupted := result.testzip():
                raise ValueError(f"Corrupted ZIP member {corrupted}")
        temporary.replace(candidate)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    except Exception:
        dataset.output.close()
        temporary.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    main()
