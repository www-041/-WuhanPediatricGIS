"""Export the section 4.5 synthetic examples through the application endpoints."""
from pathlib import Path

from fastapi.testclient import TestClient

from backend.wpgis_api.main import app


def main():
    output = Path(__file__).resolve().parents[1] / "outputs" / "chen_miao_synthetic"
    output.mkdir(parents=True, exist_ok=True)
    parameters = {"mode": "synthetic_demo", "thresholds_m": [3000, 5000], "k_values": [0, 1, 2, 3, 5]}
    with TestClient(app) as client:
        for name, query in [
            ("summary.csv", {"format": "csv", "detail": "summary"}),
            ("by_grid.csv", {"format": "csv", "detail": "by_grid"}),
            ("comparison.json", {"format": "json"}),
        ]:
            response = client.post("/api/analysis/download", params=query, json=parameters)
            response.raise_for_status()
            (output / name).write_bytes(response.content)


if __name__ == "__main__":
    main()
