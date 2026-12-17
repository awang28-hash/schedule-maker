import argparse
import csv
import json
import random
import re
from pathlib import Path


def parse_availability(
    raw_value: str | None,
    col_name: str,
    line_num: int,
    allowed_slots: set[str] | None = None,
) -> set[str]:
    if raw_value is None:
        return set()
    text = raw_value.strip()
    if not text:
        return set()

    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                raw_items = {
                    str(item).strip().strip("'\"")
                    for item in parsed
                    if str(item).strip().strip("'\"")
                }
            else:
                raw_items = set()
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Invalid JSON list in '{col_name}' at line {line_num}: {text}"
            ) from exc
    else:
        parts = re.split(r"[;|,]", text)
        raw_items = {
            part.strip().strip("'\"")
            for part in parts
            if part.strip().strip("'\"")
        }

    if allowed_slots is not None:
        return {item for item in raw_items if item in allowed_slots}
    return raw_items


def find_all_schedules(
    entries: list[tuple[str, set[str]]],
    time_slots: list[str],
    parallel_count: int,
) -> list[list[list[str]]]:
    num_slots = len(time_slots)
    total_positions = num_slots * parallel_count

    if total_positions == 0:
        return []
    if len(entries) < total_positions:
        return []

    positions: list[tuple[int, int, str]] = [
        (s_idx, p_idx, slot_time)
        for s_idx, slot_time in enumerate(time_slots)
        for p_idx in range(parallel_count)
    ]

    eligible_by_pos: list[list[int]] = []
    for _, _, slot_time in positions:
        eligible = [idx for idx, (_, avail) in enumerate(entries) if slot_time in avail]
        if not eligible:
            return []
        eligible_by_pos.append(eligible)

    all_schedules: list[list[list[str]]] = []
    current_grid: list[list[str]] = [[""] * parallel_count for _ in range(num_slots)]
    used_indices: set[int] = set()

    def backtrack(pos_idx: int) -> None:
        if pos_idx == total_positions:
            all_schedules.append([row[:] for row in current_grid])
            return

        s_idx, p_idx, _ = positions[pos_idx]
        for entry_idx in eligible_by_pos[pos_idx]:
            if entry_idx in used_indices:
                continue
            used_indices.add(entry_idx)
            current_grid[s_idx][p_idx] = entries[entry_idx][0]
            backtrack(pos_idx + 1)
            current_grid[s_idx][p_idx] = ""
            used_indices.remove(entry_idx)

    backtrack(0)
    return all_schedules


def write_sampled_schedules_csv(
    sampled_schedules: list[list[list[str]]],
    time_slots: list[str],
    parallel_count: int,
    output_path: Path,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = ["schedule_id", "time_slot"] + [
        f"parallel_{i + 1}" for i in range(parallel_count)
    ]

    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for sched_num, grid in enumerate(sampled_schedules, start=1):
            for slot_idx, slot_time in enumerate(time_slots):
                row_dict: dict[str, str | int] = {
                    "schedule_id": sched_num,
                    "time_slot": slot_time,
                }
                for p_idx in range(parallel_count):
                    row_dict[f"parallel_{p_idx + 1}"] = grid[slot_idx][p_idx]
                writer.writerow(row_dict)


def run_schedule_builder(config_path: Path) -> None:
    with config_path.open("r", encoding="utf-8") as f:
        cfg = json.load(f)

    input_dir = Path(cfg["input_dir"])
    if not input_dir.is_absolute():
        input_dir = (config_path.parent / input_dir).resolve()

    input_csv_name = cfg.get("input_csv")
    if input_csv_name:
        csv_path = input_dir / input_csv_name
    else:
        csv_files = sorted(input_dir.glob("*.csv"))
        if not csv_files:
            raise FileNotFoundError(f"No CSV files found in input_dir: {input_dir}")
        csv_path = csv_files[0]

    if not csv_path.exists():
        raise FileNotFoundError(f"Input CSV not found: {csv_path}")

    name_col = cfg["name_column"]
    avail_col = cfg["availability_column"]
    time_slots = [
        str(t).strip().strip("'\"")
        for t in cfg["time_slots"]
        if str(t).strip().strip("'\"")
    ]
    allowed_slots = set(time_slots)
    parallel_count = int(cfg["parallel_count"])
    sample_count = int(cfg.get("sample_count", 1))
    seed = cfg.get("random_seed")

    if parallel_count < 1:
        raise ValueError("parallel_count must be at least 1.")
    if not time_slots:
        raise ValueError("time_slots must contain at least one time.")

    entries: list[tuple[str, set[str]]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"CSV has no header row: {csv_path}")
        for required_col in (name_col, avail_col):
            if required_col not in reader.fieldnames:
                raise ValueError(
                    f"Column '{required_col}' missing from {csv_path}. "
                    f"Available: {reader.fieldnames}"
                )

        for line_num, row in enumerate(reader, start=2):
            name = (row.get(name_col) or "").strip()
            if not name:
                raise ValueError(f"Empty '{name_col}' at line {line_num} in {csv_path}.")
            raw_cell = row.get(avail_col)
            avail = parse_availability(
                raw_cell,
                avail_col,
                line_num,
                allowed_slots=allowed_slots,
            )
            entries.append((name, avail))

    all_schedules = find_all_schedules(entries, time_slots, parallel_count)
    total_found = len(all_schedules)
    print(f"Total potential schedules found: {total_found}")

    if total_found == 0:
        print("No valid schedules could be formed with the given constraints.")
        return

    rng = random.Random(seed)
    actual_sample_size = min(sample_count, total_found)
    sampled = rng.sample(all_schedules, k=actual_sample_size)

    output_cfg = Path(cfg.get("output_csv", "sampled_schedules.csv"))
    stem = output_cfg.stem
    suffix = output_cfg.suffix or ".csv"
    output_dir = config_path.parent / "data" / "output_sched"

    for idx, grid in enumerate(sampled, start=1):
        out_file = output_dir / f"{stem}_{idx}{suffix}"
        write_sampled_schedules_csv([grid], time_slots, parallel_count, out_file)
        print(f"Wrote schedule {idx} to {out_file}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate schedules from JSON config and CSV.")
    parser.add_argument(
        "config_file",
        nargs="?",
        default=str(Path(__file__).parent / "config_sched.json"),
        help="Path to schedule JSON config (default: config_sched.json)",
    )
    args = parser.parse_args()
    run_schedule_builder(Path(args.config_file))