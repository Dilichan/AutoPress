import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from html import escape
from os.path import relpath
from pathlib import Path
from statistics import median
from typing import Any
from urllib.parse import quote

Number = int | float
Data = dict[str, Any]


def cycle_stat(cycles: list[Data], metric: str, statistic: str) -> Number | None:
    values = [
        value for cycle in cycles
        if (value := cycle.get("timing", {}).get(metric, {}).get(statistic)) is not None
    ]
    return (max(values) if statistic == "max_ms" else median(values)) if values else None


def renderer_samples(metrics: Data, cycles: list[Data]) -> list[Data]:
    return [*metrics.get("render_samples", []), *(
        sample for cycle in cycles for sample in (cycle.get("visualization") or {}).get(
            "render_samples", []
        )
    )]


def compatibility_key(
    report: Data, result: Data, metrics: Data, cycles: list[Data], samples: list[Data],
) -> str | None:
    metadata = report.get("metadata", {})
    hardware = metadata.get("hardware", {})
    version = report.get("benchmark_schema")
    workload = report.get("workload")
    fingerprints = [cycle.get("fingerprint") for cycle in cycles]
    display = sorted({
        (s["width"], s["height"], s["pixel_ratio"])
        for s in samples if {"width", "height", "pixel_ratio"} <= s.keys()
    })
    if (
        version != 3 or not workload or not fingerprints or None in fingerprints
        or not report.get("entropy_seed") or not hardware or hardware.get("error")
        or metadata.get("git", {}).get("dirty") is not False or not metadata.get("runtime")
        or result.get("status") != "PASS"
        or (
            report.get("requested_backend") is not None
            and (not display or not metrics.get("display"))
        )
    ):
        return None

    key = [version, report.get("benchmark_type"), report.get("profile"), result["pattern"],
           workload, report["entropy_seed"], fingerprints, hardware, metadata["runtime"], display,
           metrics.get("display"), report.get("trace_detail", "full")]
    return sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:10]


def collect(root: Path) -> tuple[list[Data], list[str]]:
    rows = []
    errors = []
    paths = [*root.rglob("results.json"), *root.glob("scenario-*.json")]
    for path in sorted(paths):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            errors.append(f"{path.relative_to(root)} — {error}")
            continue
        if not isinstance(report, dict) or not isinstance(report.get("results"), list):
            errors.append(f"{path.relative_to(root)} — неизвестная структура отчёта")
            continue

        for result in report["results"] or [{}]:
            if not isinstance(result, dict):
                errors.append(f"{path.relative_to(root)} — неизвестная структура сценария")
                continue
            if path.name.startswith("scenario-"):
                result = {"metrics": result, "pattern": result.get("pattern"),
                          "status": result.get("correctness", "UNKNOWN")}
            metrics = result.get("metrics", {})
            cycles = metrics.get("cycle_diagnostics", [])
            samples = renderer_samples(metrics, cycles)
            resources = [
                {"cycle": cycle.get("cycle"), **cycle["resources"]}
                for cycle in [*cycles, *metrics.get("memory_history", [])] if cycle.get("resources")
            ]
            worker_peak = max((
                tree["working_set_mb"]
                for sample in resources if sample and (worker := sample.get("gpu_worker"))
                and (tree := worker.get("tree_totals")) and tree.get("working_set_mb") is not None
            ), default=None)
            parent = metrics.get("memory_after", {})
            backends = sorted({s["backend"] for s in samples if s.get("backend")})
            schedulers = sorted({c["scheduler_final"] for c in cycles if c.get("scheduler_final")})
            reasons = sorted({s["fallback_reason"] for s in samples if s.get("fallback_reason")})
            rows.append({
                "path": path, "timestamp": report.get("timestamp", path.parent.name),
                "version": report.get("version"), "commit": report.get("git_commit", "")[:7],
                "git": report.get("metadata", {}).get("git", {}),
                "profile": report.get("profile"),
                "kind": report.get("benchmark_type", metrics.get("benchmark_type")),
                "pattern": result.get("pattern"),
                "status": result.get("status", report.get("status", "ERROR")),
                "group": compatibility_key(report, result, metrics, cycles, samples),
                "requested_backend": report.get(
                    "requested_backend", metrics.get("requested_backend")
                ),
                "backend": ", ".join(backends),
                "requested_scheduler": report.get("requested_scheduler"),
                "scheduler": ", ".join(schedulers), "fallback": " / ".join(reasons),
                "frame_ms": metrics.get("rendering", {}).get("p50_ms"),
                "updates_ms": metrics.get("progress", {}).get("mean_ms"),
                "absolute_ms": cycle_stat(cycles, "absolute_timeline_error", "max_ms"),
                "cpu": metrics.get("cpu_core_percent"),
                "peak_ws": parent.get("peak_working_set_mb"),
                "peak_commit": parent.get("peak_commit_mb"), "worker_peak": worker_peak,
                "resources": resources,
                "hardware": report.get("metadata", {}).get("hardware", {}),
                "runtime": report.get("metadata", {}).get("runtime", {}),
                "error": result.get("error") or (result.get("log") if result.get("status") in (
                    "FAIL", "ERROR", "TIMEOUT", "INTERRUPTED"
                ) else ""),
                **{stat: cycle_stat(cycles, "interval_error", stat)
                   for stat in ("p50_ms", "p95_ms", "p99_ms", "max_ms")},
            })
    return sorted(rows, key=lambda row: row["timestamp"]), errors


def format_value(value: object) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return escape(str(value))


def table(headers: list[str], rows: list[list[str]]) -> str:
    heading = "".join(f"<th>{escape(h)}</th>" for h in headers)
    contents = "".join("<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>"
                       for row in rows)
    return (
        f"<div class=table><table><thead><tr>{heading}</tr></thead>"
        f"<tbody>{contents}</tbody></table></div>"
    )


def comparison_tables(rows: list[Data]) -> str:
    groups: dict[str, list[Data]] = defaultdict(list)
    for row in rows:
        if row["group"]:
            groups[row["group"]].append(row)

    comparisons = []
    regressions = []
    for group, compatible in groups.items():
        if len(compatible) < 2:
            continue
        previous: dict[tuple[object, ...], Data] = {}
        for row in compatible:
            mode = (row["backend"], row["scheduler"], row["fallback"])
            frame = row["frame_ms"] if row["kind"] == "render" else row["max_ms"]
            comparisons.append([format_value(item) for item in (
                group, row["pattern"], row["version"], row["commit"], *mode[:2], frame,
            )])
            if mode in previous and row["commit"] != previous[mode]["commit"]:
                old = previous[mode]
                metric = "frame_ms" if row["kind"] == "render" else "max_ms"
                if (baseline := old[metric]) is not None and frame is not None and frame > baseline:
                    regressions.append([format_value(item) for item in (
                        group, *mode[:2], old["commit"], row["commit"], baseline, frame,
                    )])
            previous[mode] = row

    if not comparisons:
        return "<p>Сопоставимых запусков в наборе нет.</p>"
    result = table(["Группа", "Сценарий", "Версия", "Коммит", "CPU/GPU", "Планировщик",
                    "Медиана кадра или максимум ошибки, мс"], comparisons)
    if regressions:
        result += "<h3>Рост задержки между коммитами</h3>" + table(
            ["Группа", "CPU/GPU", "Планировщик", "До", "После", "До, мс", "После, мс"], regressions
        )
    return result


def render_report(rows: list[Data], errors: list[str], output: Path) -> str:
    statuses = Counter(row["status"] for row in rows)
    summary = ", ".join(
        f"{escape(status)} {count}" for status, count in sorted(statuses.items())
    )
    table_rows = []
    machines: dict[str, int] = {}
    histories = []
    for row in reversed(rows):
        path = quote(Path(relpath(row["path"], output.parent)).as_posix())
        gpu = f'{row["requested_backend"]} → {row["backend"]}' if row["backend"] else None
        scheduler = (
            f'{row["requested_scheduler"]} → {row["scheduler"]}' if row["scheduler"] else None
        )
        raw = f'<a href="{path}">{escape(row["path"].parent.name)}</a>'
        metadata = json.dumps({"hardware": row["hardware"], "runtime": row["runtime"]},
                              ensure_ascii=False, sort_keys=True, indent=2)
        if metadata not in machines:
            machines[metadata] = len(machines) + 1
        commit = row["commit"] + ("*" if row["git"].get("dirty") else "")
        values = [
            row["version"], commit, row["profile"], row["kind"], row["pattern"], row["status"],
        ]
        values += [gpu, scheduler, row["group"], machines[metadata]]
        values += [row[key] for key in ("p50_ms", "p95_ms", "p99_ms", "max_ms", "absolute_ms",
                                       "frame_ms", "updates_ms", "cpu", "peak_ws", "peak_commit",
                                       "worker_peak", "fallback", "error")]
        table_rows.append([raw, *(format_value(value) for value in values)])
        if row["resources"]:
            resource_rows = []
            for sample in row["resources"]:
                worker = sample.get("gpu_worker") or {}
                processes = [("Бенчмарк", sample.get("benchmark_process")),
                             ("Дерево GPU", worker.get("tree_totals")), ("GPU PID", worker)]
                for name, process in processes:
                    if process:
                        resource_rows.append([format_value(item) for item in (
                            sample["cycle"], name, process.get("working_set_mb"),
                            process.get("commit_mb"), process.get("threads"),
                            process.get("handles"), process.get("error"),
                        )])
            histories.append(f"<details><summary>{raw}</summary>" + table(
                ["Цикл", "Процесс", "WS, МиБ", "Commit, МиБ", "Потоки", "Дескрипторы", "Ошибка"],
                resource_rows,
            ) + "</details>")

    chart_rows = [row for row in rows if row["max_ms"] is not None and row["group"]]
    chart = []
    limit = max((row["max_ms"] for row in chart_rows), default=1) or 1
    for row in chart_rows[-24:]:
        label = " · ".join(
            str(row[x] or "—") for x in ("commit", "profile", "backend", "scheduler")
        )
        value = row["max_ms"]
        chart.append(f'<div class=bar><span>{escape(label)}</span><meter min="0" max="{limit}" '
                     f'value="{value}">{value}</meter><b>{value:.2f} мс</b></div>')
    notes = "".join(f"<li>{escape(error)}</li>" for error in errors)
    hardware = "".join(f"<details><summary>Конфигурация {index}</summary>"
                       f"<pre>{escape(data)}</pre></details>" for data, index in machines.items())
    details = table([
        "Отчёт", "Версия", "Коммит", "Профиль", "Проверка", "Сценарий", "Статус",
        "Рендерер", "Планировщик", "Группа", "Конфигурация", "P50, мс", "P95, мс", "P99, мс",
        "Максимум, мс", "Максимум от дедлайна, мс", "Кадр, мс", "Прогресс, мс", "CPU, % ядра",
        "Пик WS, МиБ", "Пик commit, МиБ", "Макс. WS дерева GPU, МиБ", "Переход на CPU", "Ошибка",
    ], table_rows)
    return f'''<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AutoPress · результаты бенчмарков</title><style>
:root{{color-scheme:dark;font:14px system-ui;background:#111722;color:#e8eef7}}
body{{margin:0 auto;padding:32px;max-width:1600px}} h1,h2,h3{{letter-spacing:-.02em}}
p,summary{{color:#bbc9dc}} a{{color:#84c7ff}} .table{{overflow:auto;margin:18px 0}}
table{{width:100%;border-collapse:collapse;background:#182232;font-variant-numeric:tabular-nums}}
th,td{{padding:8px 11px;border-bottom:1px solid #303d51;text-align:left;white-space:nowrap}}
th{{background:#223149}} tr:nth-child(even) td{{background:#1d293b}}
.bar{{display:grid;grid-template-columns:minmax(14em,1fr) 2fr 6em;gap:12px;align-items:center}}
meter{{width:100%;height:1em}} details{{margin:8px 0}} pre{{white-space:pre-wrap}}
</style><main><h1>AutoPress · результаты бенчмарков</h1><p>{len(rows)} сценариев · {summary}</p>
<h2>Ошибки интервалов</h2><p>График показывает максимум в последних совместимых запусках.
Сравнения внутри одной группы используют одинаковые версию схемы, нагрузку, seed и конфигурацию.
В таблице P50, P95 и P99 представлены медианами соответствующих показателей по циклам.</p>
{''.join(chart)}<h2>Сопоставимые прогоны</h2>{comparison_tables(rows)}
<h2>Все прогоны</h2><p>Прочерк в поле группы означает, что автоматическое сравнение недоступно.
Звёздочка рядом с коммитом обозначает локальные изменения.
CPU измерен для процесса бенчмарка. Память GPU-воркера показана отдельно.</p>{details}
<h2>Ресурсы по циклам</h2><p>Рабочий набор дерева GPU суммируется по процессам в момент замера.
Общие страницы могут входить в эту сумму несколько раз.</p>{''.join(histories)}
<h2>Конфигурации</h2>{hardware}<h2>Ошибки чтения отчётов</h2><ul>{notes}</ul></main></html>'''


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a local HTML benchmark report")
    parser.add_argument("--input", type=Path, default=Path("build/benchmarks"))
    parser.add_argument("--output", type=Path, default=Path("build/benchmarks/comparison.html"))
    args = parser.parse_args()
    rows, errors = collect(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_report(rows, errors, args.output), encoding="utf-8")
    print(f"Report: {args.output} ({len(rows)} scenarios)")


if __name__ == "__main__":
    main()
