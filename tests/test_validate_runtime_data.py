from __future__ import annotations

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_runtime_data import validate_cut_centers, validate_repository, validate_rows


class RuntimeDataValidationTests(unittest.TestCase):
    def test_current_runtime_data_is_publishable(self) -> None:
        counts = validate_repository(ROOT)
        self.assertGreater(counts["centros"], 0)
        self.assertGreater(counts["personas"], 0)
        self.assertGreater(counts["puestos"], 0)

    def test_rejects_a_row_with_the_wrong_width(self) -> None:
        with self.assertRaisesRegex(ValueError, "fila 1"):
            validate_rows("ejemplo", [[1, 2], [3]], ["a", "b"])

    def test_requires_a_locatable_center_for_each_new_cut(self) -> None:
        for period in ("inicio", "curso"):
            for centers in ([], [["46033164", None, None]], [["46033164", 0, 0]]):
                with self.subTest(period=period, centers=centers):
                    payload = {"center_format": ["codigo", "lat", "lon"], "centers": centers,
                               "cut_format": ["codigoCentro"], "cuts": {p: {"rows": []} for p in ("inicio", "curso")}}
                    payload["cuts"][period]["rows"] = [["46033164"]]
                    with self.assertRaisesRegex(ValueError, period + ".*46033164"):
                        validate_cut_centers(payload)
                    payload["centers"] = [["46033164", 39.4525976, -0.3937719]]
                    validate_cut_centers(payload)


if __name__ == "__main__":
    unittest.main()
