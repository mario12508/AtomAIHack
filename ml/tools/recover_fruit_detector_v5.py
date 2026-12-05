import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

# Paste this cell into the original Kaggle notebook. An explicit path can point
# to a saved ZIP, its unpacked directory, or the winning YOLO11m best.pt.
RECOVERY_SOURCE = None
WORKING = Path("/kaggle/working")
ORIGINAL_RUN = Path("/kaggle/temp/fruit-training-a2m9kkks")
ARCHIVE_NAME = "fruit_detector_v5.zip"


def recover(working=WORKING, run=ORIGINAL_RUN, source=RECOVERY_SOURCE):
    original = working / ARCHIVE_NAME
    output = working / "fruit_detector_v5_recovered.zip"
    location = Path(source) if source else None
    if location is None:
        if original.is_file():
            return original
        bundle = run / "fruit_detector_v5"
        checkpoint = run / "training_yolo11m_640" / "weights" / "best.pt"
        if (bundle / "best.pt").is_file() and (bundle / "inference.json").is_file():
            location = bundle
        elif checkpoint.is_file():
            location = checkpoint
        else:
            saved = sorted(Path("/kaggle/input").rglob(ARCHIVE_NAME))
            if len(saved) != 1:
                raise FileNotFoundError(
                    "Check Output in the saved Kaggle version. Set RECOVERY_SOURCE if a ZIP or best.pt survives."
                )
            location = saved[0]

    if location.is_dir():
        if not (location / "best.pt").is_file() or not (location / "inference.json").is_file():
            raise FileNotFoundError("Choose a folder containing best.pt and inference.json.")
        shutil.make_archive(str(output.with_suffix("")), "zip", location)
    elif location.is_file() and location.suffix.lower() == ".zip":
        if location.resolve() == output.resolve():
            return output
        shutil.copyfile(location, output)
    elif location.is_file() and location.suffix.lower() == ".pt":
        # The values below come from the completed run in atomaihack (5).ipynb.
        targets = {"0": "apple", "1": "banana", "2": "pear", "3": "orange"}
        config = {
            "weights": "best.pt",
            "sha256": hashlib.sha256(location.read_bytes()).hexdigest(),
            "model": "yolo11m",
            "training_recipe": "yolo11m_640",
            "classes": targets,
            "model_classes": {**targets, "4": "potato"},
            "predict_kwargs": {
                "imgsz": 640, "conf": 0.35, "iou": 0.50, "max_det": 100,
                "rect": False, "agnostic_nms": False, "half": False, "classes": [0, 1, 2, 3],
            },
            "confidence_by_class": {"0": 0.85, "1": 0.45, "2": 0.70, "3": 0.35},
            "preprocessing": "Pillow ImageOps.exif_transpose, convert RGB",
        }
        with TemporaryDirectory() as temp_dir:
            bundle = Path(temp_dir)
            shutil.copyfile(location, bundle / "best.pt")
            (bundle / "inference.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
            shutil.make_archive(str(output.with_suffix("")), "zip", bundle)
    else:
        raise FileNotFoundError(location)

    with ZipFile(output) as archive:
        if archive.testzip() is not None or not {"best.pt", "inference.json"} <= set(archive.namelist()):
            raise ValueError(f"Incomplete model archive {output}")
    return output


if __name__ == "__main__":
    recovered = recover()
    print(f"{recovered} ({recovered.stat().st_size:,} bytes). Download it from Kaggle Output.")
