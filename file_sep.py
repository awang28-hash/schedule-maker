import csv
import json
from pathlib import Path


def sanitize_filename_part(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in value.strip())


def split_csv_by_type(config_path: Path) -> None:
    with config_path.open("r", encoding="utf-8") as f:
        config = json.load(f)

    required_keys = ["sep_file_path", "column_name", "type_1", "type_2"]
    for key in required_keys:
        if key not in config or not isinstance(config[key], str) or not config[key].strip():
            raise ValueError(f"Missing or invalid config key: '{key}'")

    input_path = Path(config["sep_file_path"])
    if not input_path.is_absolute():
        input_path = (config_path.parent / input_path).resolve()

    if not input_path.exists():
        raise FileNotFoundError(f"Input CSV not found: {input_path}")

    col_name = config["column_name"]
    type_1 = config["type_1"]
    type_2 = config["type_2"]

    if type_1 == type_2:
        raise ValueError("type_1 and type_2 must be different values.")

    rows_type_1: list[dict[str, str]] = []
    rows_type_2: list[dict[str, str]] = []

    with input_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError(f"CSV file is empty or missing a header row: {input_path}")
        if col_name not in reader.fieldnames:
            raise ValueError(
                f"Column '{col_name}' not found in CSV. Available columns: {reader.fieldnames}"
            )

        fieldnames = reader.fieldnames

        for line_num, row in enumerate(reader, start=2):
            raw_val = row.get(col_name)
            val = "" if raw_val is None else raw_val.strip()

            if val == type_1:
                rows_type_1.append(row)
            elif val == type_2:
                rows_type_2.append(row)
            else:
                raise ValueError(
                    f"Unexpected value '{val}' in column '{col_name}' at line {line_num}. "
                    f"Expected only '{type_1}' or '{type_2}'."
                )

    output_dir = input_path.parent / "output_sep"
    output_dir.mkdir(parents=True, exist_ok=True)

    out_1_path = output_dir / f"{input_path.stem}_{sanitize_filename_part(type_1)}{input_path.suffix}"
    out_2_path = output_dir / f"{input_path.stem}_{sanitize_filename_part(type_2)}{input_path.suffix}"

    for out_path, rows in [(out_1_path, rows_type_1), (out_2_path, rows_type_2)]:
        with out_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    print(f"Wrote {len(rows_type_1)} rows to {out_1_path}")
    print(f"Wrote {len(rows_type_2)} rows to {out_2_path}")


if __name__ == "__main__":
    default_config = Path(__file__).parent / "config_sep.json"
    split_csv_by_type(default_config)