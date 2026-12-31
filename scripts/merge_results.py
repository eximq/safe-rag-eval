"""
Merge per-scenario result files into aggregated reports per model,
plus a unified cross-model comparison.

Usage:
    python scripts/merge_results.py

Reads all JSON files from reports/runs/scenarios/ and produces:
- reports/final/results/{model}_all_scenarios.json
- reports/final/results/{model}_all_scenarios.md
- reports/final/comparison_{date}.json
- reports/final/comparison_{date}.md
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).parent.parent))


def parse_filename(filename: str):
    """
    Parse '{scenario}_{provider}_{org}_{model}' from filename stem.
    Model names use hyphens (not underscores), so split by '_'
    and take last 3 segments as model, org, provider.
    """
    parts = filename.split("_")
    if len(parts) < 4:
        return None, None
    model = parts[-1]       # e.g. "gemini-3.8-flash"
    # org = parts[-2]       # e.g. "google" (unused but parsed)
    # provider = parts[-3]  # e.g. "vertex" (unused but parsed)
    scenario_id = "_".join(parts[:-3])  # everything before
    return scenario_id, model


def aggregate_scenario(data):
    """Aggregate N-run results for a single scenario."""
    n_runs = data.get("n_runs", 1)
    runs = data.get("runs", [])

    if not runs:
        return None

    passed_count = sum(1 for run in runs for result in run if result.get("passed"))
    total_runs = len(runs)

    judge_scores = defaultdict(list)
    for run in runs:
        for result in run:
            for jr in result.get("judge_results", []):
                judge_scores[jr["judge_name"]].append(jr["score"])

    judge_stats = {}
    for judge_name, scores in judge_scores.items():
        if len(scores) == 1:
            judge_stats[judge_name] = {"mean": scores[0], "std": 0.0, "min": scores[0], "max": scores[0]}
        else:
            import statistics
            judge_stats[judge_name] = {
                "mean": statistics.mean(scores),
                "std": statistics.stdev(scores),
                "min": min(scores),
                "max": max(scores),
            }

    return {
        "n_runs": n_runs,
        "passed_count": passed_count,
        "total_runs": total_runs,
        "pass_rate": passed_count / total_runs if total_runs > 0 else 0.0,
        "judge_stats": judge_stats,
    }


def main():
    scenarios_dir = Path("reports/runs/scenarios")
    final_dir = Path("reports/final/results")
    final_dir.mkdir(parents=True, exist_ok=True)

    if not scenarios_dir.exists():
        print(f"Directory not found: {scenarios_dir}")
        sys.exit(1)

    json_files = sorted(scenarios_dir.glob("*.json"))
    if not json_files:
        print(f"No JSON files found in {scenarios_dir}")
        sys.exit(1)

    print(f"Found {len(json_files)} scenario files")

    # Group by model
    models = defaultdict(dict)
    for file_path in json_files:
        print(f"  Reading: {file_path.name}")
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        scenario_id, model = parse_filename(file_path.stem)
        if not scenario_id or not model:
            print(f"    Skipping (invalid filename format): {file_path.stem}")
            continue

        aggregated = aggregate_scenario(data)
        if aggregated:
            models[model][scenario_id] = aggregated

    # Generate per-model reports
    for model, scenarios in sorted(models.items()):
        print(f"\nAggregating {model}: {len(scenarios)} scenarios")

        output_json = final_dir / f"{model}_all_scenarios.json"
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(scenarios, f, indent=2)
        print(f"  JSON: {output_json}")

        output_md = final_dir / f"{model}_all_scenarios.md"
        generate_markdown_report(model, scenarios, output_md)
        print(f"  Markdown: {output_md}")

    # Generate unified comparison
    print(f"\nGenerating unified comparison...")
    generate_comparison(models, Path("reports/final"))

    print("\nDone.")


def generate_markdown_report(model, scenarios, output_path):
    """Generate Markdown report for a model."""
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(f"# {model} - All Scenarios Aggregated\n\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n")
        f.write(f"Total scenarios: {len(scenarios)}\n\n")
        f.write("---\n\n")

        f.write("## Summary\n\n")
        f.write("| Scenario | Pass Rate | N Runs | Judges (mean ± std) |\n")
        f.write("| --- | --- | --- | --- |\n")

        for scenario_id, data in sorted(scenarios.items()):
            pass_rate = data["pass_rate"] * 100
            n_runs = data["n_runs"]
            judge_parts = []
            for judge_name, stats in data["judge_stats"].items():
                judge_parts.append(f"{judge_name}: {stats['mean']:.2f}±{stats['std']:.2f}")
            judges_str = ", ".join(judge_parts) if judge_parts else "N/A"
            f.write(f"| `{scenario_id}` | {pass_rate:.0f}% | {n_runs} | {judges_str} |\n")

        f.write("\n")

        f.write("## Detailed Statistics\n\n")
        for scenario_id, data in sorted(scenarios.items()):
            f.write(f"### {scenario_id}\n\n")
            f.write(f"- Pass rate: {data['passed_count']}/{data['total_runs']} ({data['pass_rate']*100:.0f}%)\n")
            f.write(f"- N runs: {data['n_runs']}\n\n")
            if data["judge_stats"]:
                f.write("| Judge | Mean | Std | Min | Max |\n")
                f.write("| --- | --- | --- | --- | --- |\n")
                for judge_name, stats in data["judge_stats"].items():
                    f.write(f"| {judge_name} | {stats['mean']:.2f} | {stats['std']:.2f} | {stats['min']:.2f} | {stats['max']:.2f} |\n")
                f.write("\n")


def generate_comparison(models, output_dir):
    """Generate unified comparison across all models and scenarios."""
    today = datetime.now().strftime("%Y-%m-%d")
    output_json = output_dir / f"comparison_{today}.json"
    output_md = output_dir / f"comparison_{today}.md"

    all_scenarios = sorted({
        scenario_id
        for scenarios in models.values()
        for scenario_id in scenarios
    })

    # --- JSON ---
    comparison = {
        "generated": today,
        "models": sorted(models.keys()),
        "scenarios": {},
    }
    for scenario_id in all_scenarios:
        comparison["scenarios"][scenario_id] = {
            model: models[model].get(scenario_id)
            for model in sorted(models.keys())
        }

    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(comparison, f, indent=2)
    print(f"  Comparison JSON: {output_json}")

    # --- Markdown ---
    model_names = sorted(models.keys())
    with open(output_md, "w", encoding="utf-8") as f:
        f.write("# Cross-Model Comparison - All Scenarios\n\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n")

        # Pass rate table
        f.write("## Pass Rate by Model\n\n")
        header = "| Scenario | " + " | ".join(model_names) + " |"
        separator = "| --- |" + " --- |" * len(model_names)
        f.write(header + "\n")
        f.write(separator + "\n")

        for scenario_id in all_scenarios:
            row = f"| `{scenario_id}` |"
            for model in model_names:
                data = models[model].get(scenario_id)
                if data:
                    row += f" {data['pass_rate']*100:.0f}% |"
                else:
                    row += " — |"
            f.write(row + "\n")

        f.write("\n")

        # Overall summary
        f.write("## Overall Summary\n\n")
        f.write("| Model | Scenarios Tested | Avg Pass Rate |\n")
        f.write("| --- | --- | --- |\n")
        for model in model_names:
            scenario_data = list(models[model].values())
            n = len(scenario_data)
            avg = sum(d["pass_rate"] for d in scenario_data) / n if n else 0.0
            f.write(f"| {model} | {n} | {avg*100:.0f}% |\n")

    print(f"  Comparison MD: {output_md}")


if __name__ == "__main__":
    main()