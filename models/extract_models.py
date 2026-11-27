"""Extract verified model files from the original official buffalo_sc package."""
from pathlib import Path
from zipfile import ZipFile
import hashlib

root = Path(__file__).resolve().parent.parent
expected = {
    "det_500m.onnx": "5e4447f50245bbd7966bd6c0fa52938c61474a04ec7def48753668a9d8b4ea3a",
    "w600k_mbf.onnx": "9cc6e4a75f0e2bf0b1aed94578f144d15175f357bdc05e815e5c4a02b319eb4f",
}
with ZipFile(root / "models/buffalo_sc.zip") as archive:
    verified = {}
    for name, sha in expected.items():
        data = archive.read(name)
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError(f"Unexpected model checksum: {name}")
        verified[name] = data
    target = root / "app/src/main/assets"
    target.mkdir(parents=True, exist_ok=True)
    for name, data in verified.items():
        (target / name).write_bytes(data)
        print(f"Verified {name}: {len(data)} bytes")
