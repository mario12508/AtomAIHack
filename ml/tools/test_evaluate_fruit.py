import unittest
from collections import Counter

from evaluate_fruit import CLASSES, accumulate, average_precision, coco_prediction, label_boxes, select_manifest_split, summarize


class EvaluationTest(unittest.TestCase):
    def test_working_metrics_penalize_duplicate_detections_and_class_swaps(self):
        boxes = [(2, 2, 8, 8), (12, 12, 20, 20)]
        truth = [("apple", boxes[0]), ("banana", boxes[1])]
        candidates = [
            {"class_name": "apple", "bbox": boxes[0], "confidence": 0.9},
            {"class_name": "apple", "bbox": boxes[0], "confidence": 0.7},
            {"class_name": "pear", "bbox": boxes[1], "confidence": 0.9},
        ]
        stats = {name: Counter() for name in CLASSES}
        accumulate(stats, truth, candidates)
        report = summarize(stats, 1, 1, 0, 0)
        self.assertEqual(report["classes"]["apple"]["precision"], 0.5)
        self.assertEqual(report["classes"]["banana"]["fn"], 1)
        self.assertEqual(report["classes"]["pear"]["fp"], 1)
        self.assertAlmostEqual(report["macro_f1"], 1 / 6)
        self.assertEqual(report["count_mae"], 1.0)
        self.assertEqual(report["count_mae_macro"], 0.75)

    def test_coco_map_with_perfect_and_empty_results(self):
        images = [{"id": 1, "width": 40, "height": 40}]
        annotation = {"id": 1, "image_id": 1, "category_id": 1, "area": 100,
                      "bbox": [10, 10, 10, 10], "iscrowd": 0}
        prediction = coco_prediction(1, {"class_name": "apple", "bbox": (10, 10, 20, 20), "confidence": .9})
        perfect = average_precision(images, [annotation], [prediction])
        self.assertAlmostEqual(perfect["map50"], 1.0)
        self.assertAlmostEqual(perfect["map50_95"], 1.0)
        self.assertEqual(average_precision(images, [annotation], [])["map50"], 0.0)
        self.assertIsNone(average_precision(images, [], [])["map50"])

    def test_manifest_excludes_reencoded_photo_and_frames_from_existing_groups(self):
        rows = [
            {"split": "train", "image": "images/train/a.jpg", "label": "labels/train/a.txt",
             "source_page": "https://commons.wikimedia.org/wiki/File:A%20mandarin.jpg", "sha256": "a"},
            {"split": "test", "image": "images/test/b.jpg", "label": "labels/test/b.txt",
             "source_page": "https://commons.wikimedia.org/wiki/File:A_mandarin.jpg", "sha256": "b"},
            {"split": "val", "image": "images/val/c.jpg", "label": "labels/val/c.txt", "group": "clip-1"},
            {"split": "test", "image": "images/test/d.jpg", "label": "labels/test/d.txt", "group": "clip-1"},
            {"split": "test", "image": "images/test/e.jpg", "label": "labels/test/e.txt"},
        ]
        pairs, excluded = select_manifest_split(rows, "test")
        self.assertEqual(pairs, [("images/test/e.jpg", "labels/test/e.txt")])
        self.assertEqual([row["reasons"] for row in excluded], [["commons_file"], ["group"]])

    def test_yolo_uses_named_category_and_allows_annotated_backgrounds(self):
        mapping = {0: "pear", 1: "potato"}
        self.assertEqual(label_boxes(b"0 .5 .5 .5 .5\n1 .4 .4 .1 .1", mapping, 40, 20, "test.txt"),
                         [("pear", (10.0, 5.0, 30.0, 15.0))])
        self.assertEqual(label_boxes(b"", mapping, 40, 20, "empty.txt"), [])
        with self.assertRaisesRegex(ValueError, "bad.txt:1"):
            label_boxes(b"9 .5 .5 .5 .5", mapping, 40, 20, "bad.txt")


if __name__ == "__main__":
    unittest.main()
