import csv
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path


SOURCE_FILE = "data1 fix.csv"
OUTPUT_FILE = "data1 fix_hasil.csv"
EXPECTED_RECORDS = 342
DECIMAL_PLACES = 2
DASHBOARD_DECIMAL_PLACES = 3
RESULT_START = 8
RESULT_COUNT = 10
UNDEFINED_LABEL = "Tidak terdefinisi"
STAT_HEADERS = [
    "Mean",
    "StdDev",
    "Max",
    "Min",
    "LSL",
    "USL",
    "Cpk Upper (CPU)",
    "Cpk Lower (CPL)",
    "Cpk",
    "Cp",
]


def parse_number(value, field_name):
    normalized = value.strip().replace(",", ".")
    try:
        return Decimal(normalized)
    except InvalidOperation as error:
        raise ValueError(f"Nilai {field_name} bukan angka: {value!r}") from error


def format_number(value, decimal_places=DECIMAL_PLACES, trim_trailing_zeros=True):
    quantum = Decimal(1).scaleb(-decimal_places)
    rounded = value.quantize(quantum, rounding=ROUND_HALF_UP)
    if rounded == 0:
        rounded = abs(rounded)
    formatted = format(rounded, "f")
    if trim_trailing_zeros and "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return formatted.replace(".", ",")


def format_metric(value, decimal_places=DECIMAL_PLACES, trim_trailing_zeros=True):
    if isinstance(value, Decimal):
        return format_number(value, decimal_places, trim_trailing_zeros)
    return value if value is not None else ""


def load_dashboard_dataset(path):
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        records = list(csv.reader(source, delimiter=";"))

    if len(records) < 4:
        raise ValueError(f"{path.name} harus berisi 3 metadata dan satu header.")

    metadata = {
        record[0].strip().upper(): record[1].strip()
        for record in records[:3]
        if len(record) >= 2
    }
    if not all(key in metadata for key in ("STYLE", "TYPE", "STAGE")):
        raise ValueError(f"{path.name} harus memiliki metadata STYLE, TYPE, dan STAGE.")

    header = records[3]
    columns = {name: index for index, name in enumerate(header)}
    gmt_columns = [
        index for index, name in enumerate(header)
        if name.startswith("GMT")
    ]
    required_columns = [
        "POM Code",
        "POM Description",
        "Additional Details",
        "FORMULA",
        "Tol (+)",
        "Tol (-)",
        "Size",
        "Spec",
        *STAT_HEADERS,
    ]
    missing_columns = [name for name in required_columns if name not in columns]
    if missing_columns or not gmt_columns:
        raise ValueError(
            f"Header {path.name} tidak lengkap: "
            f"{', '.join(missing_columns) if missing_columns else 'kolom GMT tidak ditemukan'}."
        )

    dashboard_rows = []
    for record_number, row in enumerate(records[4:], start=5):
        if len(row) != len(header):
            raise ValueError(
                f"Record CSV {record_number} pada {path.name} seharusnya memiliki "
                f"{len(header)} kolom, ditemukan {len(row)}."
            )
        dashboard_rows.append(
            {
                "style": metadata["STYLE"],
                "type": metadata["TYPE"],
                "stage": metadata["STAGE"],
                "code": row[columns["POM Code"]],
                "description": row[columns["POM Description"]],
                "details": row[columns["Additional Details"]],
                "formula": row[columns["FORMULA"]],
                "tolerancePlus": row[columns["Tol (+)"]],
                "toleranceMinus": row[columns["Tol (-)"]],
                "size": row[columns["Size"]],
                "target": row[columns["Spec"]],
                "mean": row[columns["Mean"]],
                "std": row[columns["StdDev"]],
                "max": row[columns["Max"]],
                "min": row[columns["Min"]],
                "lsl": row[columns["LSL"]],
                "usl": row[columns["USL"]],
                "cpu": row[columns["Cpk Upper (CPU)"]],
                "cpl": row[columns["Cpk Lower (CPL)"]],
                "cpk": row[columns["Cpk"]],
                "cp": row[columns["Cp"]],
                "results": [row[index] for index in gmt_columns],
            }
        )

    return {
        "style": metadata["STYLE"],
        "type": metadata["TYPE"],
        "stage": metadata["STAGE"],
    }, dashboard_rows


def calculate(row):
    tolerance_plus = parse_number(row[4], "Tol (+)")
    tolerance_minus = parse_number(row[5], "Tol (-)")
    spec = parse_number(row[7], "Spec")
    samples = [
        parse_number(value, f"GMT {index + 1}")
        for index, value in enumerate(row[RESULT_START : RESULT_START + RESULT_COUNT])
    ]

    if tolerance_plus < 0 or tolerance_minus < 0:
        raise ValueError("Tol (+) dan Tol (-) harus bernilai positif atau nol.")
    if len(samples) != RESULT_COUNT:
        raise ValueError(f"Harus ada tepat {RESULT_COUNT} nilai GMT.")

    mean = sum(samples, Decimal(0)) / Decimal(RESULT_COUNT)
    variance = sum(((value - mean) ** 2 for value in samples), Decimal(0)) / Decimal(
        RESULT_COUNT - 1
    )
    stddev = variance.sqrt()
    maximum = max(samples)
    minimum = min(samples)
    lsl = spec - tolerance_minus
    usl = spec + tolerance_plus

    if stddev == 0:
        cpu = cpl = cpk = cp = UNDEFINED_LABEL
        reason = "StdDev = 0"
    elif tolerance_plus == 0 and tolerance_minus == 0:
        cpu = (usl - mean) / (Decimal(3) * stddev)
        cpl = (mean - lsl) / (Decimal(3) * stddev)
        cpk = min(cpu, cpl)
        cp = (usl - lsl) / (Decimal(6) * stddev)
        reason = "Kedua toleransi = 0"
    else:
        cpu = (usl - mean) / (Decimal(3) * stddev)
        cpl = (mean - lsl) / (Decimal(3) * stddev)
        cpk = min(cpu, cpl)
        cp = (usl - lsl) / (Decimal(6) * stddev)
        reason = (
            "Toleransi satu sisi"
            if tolerance_plus == 0 or tolerance_minus == 0
            else None
        )

    raw_metrics = [mean, stddev, maximum, minimum, lsl, usl, cpu, cpl, cpk, cp]
    formatted_metrics = [format_metric(value) for value in raw_metrics]
    return formatted_metrics, {
        "mean": mean,
        "stddev": stddev,
        "maximum": maximum,
        "minimum": minimum,
        "lsl": lsl,
        "usl": usl,
        "cpu": cpu,
        "cpl": cpl,
        "cpk": cpk,
        "cp": cp,
        "samples": samples,
        "tolerance_plus": tolerance_plus,
        "tolerance_minus": tolerance_minus,
        "spec": spec,
        "reason": reason,
    }


def display_number(value):
    return format_number(value)


def show_example(record_number, row, metrics):
    sample_text = ", ".join(display_number(value) for value in metrics["samples"])
    sample_sum = sum(metrics["samples"], Decimal(0))
    squared_deviation_sum = sum(
        ((value - metrics["mean"]) ** 2 for value in metrics["samples"]), Decimal(0)
    )
    print(f"\nRecord {record_number}: {row[0]} | {row[1]} | Size {row[6]}")
    print(f"GMT 1-10: {sample_text}")
    print(
        f"Mean = {display_number(sample_sum)} / 10 = "
        f"{display_number(metrics['mean'])}"
    )
    print(
        f"StdDev sampel = sqrt({display_number(squared_deviation_sum)} / 9) = "
        f"{display_number(metrics['stddev'])}"
    )
    print(
        f"Max = {display_number(metrics['maximum'])}; "
        f"Min = {display_number(metrics['minimum'])}"
    )
    print(
        f"LSL = {display_number(metrics['spec'])} - "
        f"{display_number(metrics['tolerance_minus'])} = "
        f"{display_number(metrics['lsl'])}; "
        f"USL = {display_number(metrics['spec'])} + "
        f"{display_number(metrics['tolerance_plus'])} = "
        f"{display_number(metrics['usl'])}"
    )
    if isinstance(metrics["cpu"], Decimal):
        print(
            f"CPU = (USL - Mean) / (3 x StdDev) = "
            f"{display_number(metrics['cpu'])}"
        )
    else:
        print("CPU = kosong")
    if isinstance(metrics["cpl"], Decimal):
        print(
            f"CPL = (Mean - LSL) / (3 x StdDev) = "
            f"{display_number(metrics['cpl'])}"
        )
    else:
        print("CPL = kosong")
    cpk_text = (
        display_number(metrics["cpk"])
        if isinstance(metrics["cpk"], Decimal)
        else metrics["cpk"] or "kosong"
    )
    cp_text = (
        display_number(metrics["cp"])
        if isinstance(metrics["cp"], Decimal)
        else metrics["cp"] or "kosong"
    )
    print(f"Cpk = {cpk_text}; Cp = {cp_text}")


def main():
    folder = Path(__file__).resolve().parent
    source_path = folder / SOURCE_FILE
    output_path = folder / OUTPUT_FILE
    dashboard_data_path = folder / "cpck-data.js"

    with source_path.open("r", encoding="utf-8-sig", newline="") as source:
        records = list(csv.reader(source, delimiter=";"))

    if len(records) < 4:
        raise ValueError("CSV harus berisi 3 record metadata dan satu header.")
    metadata = records[:3]
    header = records[3]
    data_rows = records[4:]

    if len(header) != 18:
        raise ValueError(f"Header seharusnya memiliki 18 kolom, ditemukan {len(header)}.")
    if len(data_rows) != EXPECTED_RECORDS:
        raise ValueError(
            f"Jumlah record data seharusnya {EXPECTED_RECORDS}, "
            f"ditemukan {len(data_rows)}."
        )

    output_records = metadata + [header + STAT_HEADERS]
    stddev_zero_records = []
    zero_tolerance_records = []
    zero_tolerance_with_stddev_zero = []
    zero_tolerance_with_stddev_computed = []
    one_sided_records = []
    examples = []
    dashboard_rows = []

    for data_index, row in enumerate(data_rows):
        record_number = data_index + 5
        if len(row) != 18:
            raise ValueError(
                f"Record CSV {record_number} seharusnya memiliki 18 kolom, "
                f"ditemukan {len(row)}."
            )

        metrics_row, metrics = calculate(row)
        output_records.append(row + metrics_row)
        dashboard_rows.append(
            {
                "style": metadata[0][1],
                "type": metadata[1][1],
                "stage": metadata[2][1],
                "code": row[0],
                "description": row[1],
                "details": row[2],
                "formula": row[3],
                "tolerancePlus": row[4],
                "toleranceMinus": row[5],
                "size": row[6],
                "target": row[7],
                "mean": format_metric(metrics["mean"], DASHBOARD_DECIMAL_PLACES, False),
                "std": format_metric(metrics["stddev"], DASHBOARD_DECIMAL_PLACES, False),
                "max": format_metric(metrics["maximum"], DASHBOARD_DECIMAL_PLACES, False),
                "min": format_metric(metrics["minimum"], DASHBOARD_DECIMAL_PLACES, False),
                "lsl": format_metric(metrics["lsl"], DASHBOARD_DECIMAL_PLACES, False),
                "usl": format_metric(metrics["usl"], DASHBOARD_DECIMAL_PLACES, False),
                "cpu": format_metric(metrics["cpu"], DASHBOARD_DECIMAL_PLACES, False),
                "cpl": format_metric(metrics["cpl"], DASHBOARD_DECIMAL_PLACES, False),
                "cpk": format_metric(metrics["cpk"], DASHBOARD_DECIMAL_PLACES, False),
                "cp": format_metric(metrics["cp"], DASHBOARD_DECIMAL_PLACES, False),
                "results": row[RESULT_START : RESULT_START + RESULT_COUNT],
            }
        )
        if metrics["tolerance_plus"] == 0 and metrics["tolerance_minus"] == 0:
            zero_tolerance_records.append(record_number)
            if metrics["stddev"] == 0:
                zero_tolerance_with_stddev_zero.append(record_number)
            else:
                zero_tolerance_with_stddev_computed.append(record_number)

        reason = metrics["reason"]
        if reason == "StdDev = 0":
            stddev_zero_records.append(record_number)
        elif reason == "Toleransi satu sisi":
            one_sided_records.append(record_number)

        example = (record_number, row, metrics)
        is_asymmetric_i = (
            row[0].strip().upper() == "I"
            and metrics["tolerance_plus"] != metrics["tolerance_minus"]
        )
        if is_asymmetric_i:
            if not any(item[1][0].strip().upper() == "I" for item in examples):
                examples.insert(0, example)
        elif (
            len(examples) < 3
            and metrics["reason"] is None
            and not any(item[1][0] == row[0] for item in examples)
        ):
            examples.append(example)

    with output_path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
        writer.writerows(output_records)

    dashboard_metadata = [{
        "style": metadata[0][1],
        "type": metadata[1][1],
        "stage": metadata[2][1],
    }]
    for result_file in ("data2 fix_hasil.csv", "data3 fix_hasil.csv"):
        dataset_metadata, dataset_rows = load_dashboard_dataset(folder / result_file)
        if dataset_metadata not in dashboard_metadata:
            dashboard_metadata.append(dataset_metadata)
        dashboard_rows.extend(dataset_rows)

    dashboard_payload = (
        "window.CPCK_META = "
        + json.dumps(dashboard_metadata, ensure_ascii=False, indent=2)
        + ";\nwindow.CPCK_DATA = "
        + json.dumps(dashboard_rows, ensure_ascii=False, indent=2)
        + ";\n"
    )
    with dashboard_data_path.open("w", encoding="utf-8", newline="\n") as dashboard_data:
        dashboard_data.write(dashboard_payload)

    print(f"File hasil: {output_path}")
    print(f"Data dashboard: {dashboard_data_path}")
    print(f"Record data diproses: {len(data_rows)}")
    print(
        f"StdDev = 0 (CPU/CPL/Cpk/Cp = {UNDEFINED_LABEL}): "
        f"{len(stddev_zero_records)}"
    )
    print(
        f"Tol (+) dan Tol (-) = 0: {len(zero_tolerance_records)} "
        f"(tumpang tindih dengan StdDev = 0: "
        f"{len(zero_tolerance_with_stddev_zero)}; selain itu metrik tetap dihitung: "
        f"{len(zero_tolerance_with_stddev_computed)})"
    )
    print(
        f"Toleransi satu sisi (CPU/CPL/Cpk/Cp semuanya dihitung): "
        f"{len(one_sided_records)}"
    )
    print(
        f"Cpk tidak dihitung: {len(stddev_zero_records)} "
        f"{UNDEFINED_LABEL} (StdDev = 0)"
    )
    print(
        f"Cp tidak dihitung: {len(stddev_zero_records)} "
        f"{UNDEFINED_LABEL} (StdDev = 0)"
    )
    print(f"Jumlah contoh untuk pemeriksaan: {min(len(examples), 3)}")
    for record_number, row, metrics in examples[:3]:
        show_example(record_number, row, metrics)


if __name__ == "__main__":
    main()
