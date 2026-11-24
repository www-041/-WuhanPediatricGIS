import json

from wpgis.cli import main


def test_cli_validate_coverage_optimize_export_synthetic_results(synthetic_dir, tmp_path, capsys):
    validate_code = main(["validate", "--data-dir", str(synthetic_dir), "--output-dir", str(tmp_path / "validate")])
    assert validate_code == 0
    assert "SYNTHETIC_TEST_ONLY" in capsys.readouterr().out
    assert json.loads((tmp_path / "validate" / "validation_report.json").read_text())["error_count"] == 0

    coverage_dir = tmp_path / "coverage"
    assert main(["coverage", "--data-dir", str(synthetic_dir), "--time", "21:00", "--day-type", "weekday", "--service", "outpatient_pediatrics", "--threshold-m", "3000", "--output-dir", str(coverage_dir)]) == 0
    summary = json.loads((coverage_dir / "coverage_summary.json").read_text())
    assert summary["covered_population"] == 180
    assert summary["data_label"] == "SYNTHETIC_TEST_ONLY"

    optimize_dir = tmp_path / "optimize"
    assert main(["optimize", "--data-dir", str(synthetic_dir), "--time", "21:00", "--day-type", "weekday", "--service", "outpatient_pediatrics", "--threshold-m", "3000", "--k", "1", "--output-dir", str(optimize_dir)]) == 0
    optimized = json.loads((optimize_dir / "optimization_summary.json").read_text())
    assert optimized["optimized_population"] == 280
    assert optimized["data_label"] == "SYNTHETIC_TEST_ONLY"


def test_cli_does_not_overwrite_without_flag(synthetic_dir, tmp_path):
    output = tmp_path / "existing"
    output.mkdir()
    (output / "prior-result.txt").write_text("preserve me", encoding="utf-8")
    assert main(["validate", "--data-dir", str(synthetic_dir), "--output-dir", str(output)]) != 0


def test_cli_error_returns_nonzero(synthetic_dir, tmp_path):
    assert main(["optimize", "--data-dir", str(synthetic_dir), "--threshold-m", "3000", "--k", "9", "--output-dir", str(tmp_path / "bad")]) != 0
