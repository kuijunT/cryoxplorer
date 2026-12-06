"""Build complete, validated dataset directories for downstream modules."""

from __future__ import annotations

from pathlib import Path

from cryoxplorer.datasets.mp import DEFAULT_MP_TIMEOUT
from cryoxplorer.datasets.reference import prepare_reference_cifs
from cryoxplorer.datasets.schema import STANDARD_COLUMNS, load_rows, validate_dataset, write_rows


def build_dataset(
    input_csv: str | Path,
    output_dir: str | Path,
    *,
    reference_dir: str | Path | None = None,
    from_mp: bool = False,
    api_key: str | None = None,
    timeout: int = DEFAULT_MP_TIMEOUT,
    overwrite: bool = False,
) -> Path:
    """Build and validate ``dataset.csv`` from a raw CSV and local/MP references."""
    input_path = Path(input_csv).expanduser().resolve()
    dataset_dir = Path(output_dir).expanduser().resolve()
    fields, rows = load_rows(input_path)
    dataset_path = dataset_dir / "dataset.csv"
    if dataset_path.exists() and not overwrite:
        raise FileExistsError(f"dataset 已存在；使用 --overwrite 允许覆盖：{dataset_path}")
    enriched, issues = prepare_reference_cifs(
        rows,
        dataset_dir,
        reference_dir=reference_dir,
        from_mp=from_mp,
        api_key=api_key,
        timeout=timeout,
        csv_parent=input_path.parent,
    )
    if issues:
        details = "; ".join(
            f"第 {issue.row_number} 行 {issue.formula or issue.material_id or issue.system_id}: {issue.reason}"
            for issue in issues
        )
        raise ValueError(f"dataset reference 不完整：{details}")

    output_fields: list[str] = list(STANDARD_COLUMNS)
    output_fields.extend(field for field in fields if field not in output_fields and not field.startswith("_"))
    validate_dataset(enriched, dataset_dir)
    return write_rows(dataset_path, enriched, output_fields)
