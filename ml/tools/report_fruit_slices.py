"""Compare saved FruitLens predictions on reproducible subsets of a test split."""

import argparse
import csv
import io
import json
from collections import Counter
from contextlib import ExitStack
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

from evaluate_fruit import CLASSES, accumulate, dataset_source, label_boxes, overlap, summarize


def load_run(path):
    run = json.loads(path.read_bytes())
    images = {image["file_name"]: image for image in run["images"]}
    if len(images) != len(run["images"]):
        raise ValueError(f"Duplicate prediction keys in {path}")
    return run["settings"], images


def report_slices(dataset, before_path, after_path):
    before_settings, before = load_run(before_path)
    after_settings, after = load_run(after_path)
    with ExitStack() as stack:
        pairs, mapping, read, _ = dataset_source(dataset, "test", stack)
        archive = stack.enter_context(ZipFile(dataset))
        with archive.open("sources.csv") as source:
            manifest = {row["image"]: row for row in csv.DictReader(io.TextIOWrapper(source, encoding="utf-8-sig"))}
        names = {name for name, _ in pairs}
        if set(before) != names or set(after) != names:
            raise ValueError("Both prediction files must cover the same complete, de-duplicated test split")
        samples = []
        for name, labels in pairs:
            old, new = before[name], after[name]
            if (old["width"], old["height"]) != (new["width"], new["height"]):
                raise ValueError(f"Image dimensions differ for {name}")
            truth = label_boxes(read(labels), mapping, new["width"], new["height"], labels)
            tags = {"all"}
            if not truth:
                tags.add("background")
            if len({category for category, _ in truth}) >= 2:
                tags.add("mixed_fruit")
            for (class_a, box_a), (class_b, box_b) in combinations(truth, 2):
                if overlap(box_a, box_b) >= 0.10:
                    tags.add("overlapping_fruit")
                    if "pear" in (class_a, class_b):
                        tags.add("overlapping_pears")
            if truth and any(int(manifest[name][n]) for n in ("potato", "lemon", "onion", "tomato", "mandarin")):
                tags.add("fruit_with_confusers")
            samples.append((tags, truth, old["detections"], new["detections"]))

    results = {}
    for tag in ("all", "background", "mixed_fruit", "overlapping_fruit", "overlapping_pears", "fruit_with_confusers"):
        subset = [(truth, old, new) for tags, truth, old, new in samples if tag in tags]
        if not subset:
            continue
        results[tag] = {"images": len(subset)}
        for index, name in enumerate(("before", "after"), start=1):
            stats = {fruit: Counter() for fruit in CLASSES}
            count_error = backgrounds = background_errors = exact = 0
            for sample in subset:
                truth, detections = sample[0], sample[index]
                accumulate(stats, truth, detections)
                count_error += abs(len(detections) - len(truth))
                backgrounds += not truth
                background_errors += not truth and bool(detections)
                exact += Counter(fruit for fruit, _ in truth) == Counter(x["class_name"] for x in detections)
            metrics = summarize(stats, len(subset), count_error, backgrounds, background_errors)
            metrics["exact_class_count_images"] = exact
            results[tag][name] = metrics
    return {
        "dataset": dataset.name,
        "split": "test",
        "before_weights_sha256": before_settings["weights_sha256"],
        "after_weights_sha256": after_settings["weights_sha256"],
        "slices": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path, help="original V7.1 YOLO archive")
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = report_slices(args.dataset, args.before, args.after)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Reported {len(report['slices'])} slices to {args.output}")


if __name__ == "__main__":
    main()
