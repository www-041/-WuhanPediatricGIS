import argparse
import sys
from pathlib import Path

from .config import load_config
from .coverage import calculate_coverage
from .exporters import export_coverage, export_optimization, export_validation, prepare_output
from .io import load_dataset
from .optimization import solve_mclp
from .validation import validate_dataset


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wpgis", description="Validate MapGIS CSV handoff data and run coverage/MCLP scenarios.")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("validate", "coverage", "optimize"):
        item = sub.add_parser(command)
        item.add_argument("--data-dir", type=Path, default=Path("data/processed"))
        item.add_argument("--config", type=Path, default=None)
        item.add_argument("--output-dir", type=Path, default=Path("outputs") / command)
        item.add_argument("--overwrite", action="store_true", help="replace files in the specified output directory")
        if command in {"coverage", "optimize"}:
            item.add_argument("--time", default="21:00")
            item.add_argument("--day-type", default="weekday")
            item.add_argument("--service", default="outpatient_pediatrics")
            item.add_argument("--threshold-m", type=float, default=None)
        if command == "optimize":
            item.add_argument("--k", type=int, required=True)
    return parser


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        config = load_config(args.config)
        data_dir = args.data_dir
        dataset = load_dataset(data_dir)
        report = validate_dataset(dataset)
        output = prepare_output(args.output_dir, args.overwrite)
        report_path = export_validation(report, output)
        print(f"Input directory: {data_dir.resolve()}")
        print(f"Rows: {report.row_counts}")
        print(f"Validation: {report.error_count} error(s), {report.warning_count} warning(s); complete={report.is_complete}")
        print(f"Data label: {report.data_label}")
        print(f"Validation report: {report_path.resolve()}")
        if report.errors:
            for issue in report.errors:
                print(f"ERROR {issue.file} row={issue.row} id={issue.record_id}: {issue.message}", file=sys.stderr)
            return 2
        if args.command == "validate":
            print("Validation command completed.")
            return 0
        threshold = args.threshold_m if args.threshold_m is not None else float(config.get("network_distance_threshold_m", 3000))
        if args.command == "coverage":
            result = calculate_coverage(dataset, args.time, args.day_type, args.service, threshold)
            if config.get("strict_distance_completeness", True) and not result.is_complete:
                raise ValueError("Coverage inputs are incomplete under strict_distance_completeness; see validation_report.json and resolve unknown relations before exporting a formal result")
            paths = export_coverage(result, output)
            print(f"Coverage: {result.covered_population:g}/{result.total_population:g}; rate={result.coverage_rate}; complete={result.is_complete}; unknown_population={result.unknown_population:g}")
        else:
            result = solve_mclp(dataset, threshold, args.k, args.day_type, args.service, args.time)
            paths = export_optimization(result, dataset, output)
            print(f"MCLP: selected={result.selected_facility_ids}; baseline={result.baseline_population:g}; optimized={result.optimized_population:g}; gain={result.newly_covered_population:g}; status={result.solver_status}")
        for path in paths:
            print(f"Output: {path.resolve()}")
        print(f"Output label: {report.data_label}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
