#!/usr/bin/env python3
"""Orchestrator for the scientific-data-visualization skill.

start   — scan inputs, detect data, write a result.json skeleton.
plot    — run the plotting pipeline on the detected data file.
finalize— contract check + assemble the final result.json.

All writes go under --work and --out; the input root is read-only.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)

DATA_EXT = (".csv", ".tsv", ".txt", ".data", ".dat", ".table")
DB_EXT = (".sqlite", ".sqlite3", ".db")


def log(m):
    sys.stderr.write(f"[run_all] {m}\n")


def load_json(p):
    try:
        with open(p, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def read_text(p, maxlen=200000):
    try:
        with open(p, "r", encoding="utf-8-sig", errors="replace") as f:
            return f.read(maxlen)
    except OSError:
        return ""


def scan(root):
    sources = []
    if not os.path.isdir(root):
        return sources
    for dirpath, _d, files in os.walk(root):
        for f in files:
            p = os.path.join(dirpath, f)
            try:
                rel = os.path.relpath(p, root).replace(os.sep, "/")
                size = os.path.getsize(p)
            except OSError:
                continue
            low = f.lower()
            role = "other"
            if low in ("case.json", "task.md", "task.txt", "resources.yaml"):
                role = "config"
            elif any(low.endswith(e) for e in DB_EXT):
                role = "database"
            elif any(low.endswith(e) for e in DATA_EXT):
                role = "data"
            sources.append({"path": p, "rel": rel, "name": f,
                            "bytes": size, "role": role})
    return sources


def find_data(sources):
    dbs = [s for s in sources if s["role"] == "database"]
    data = [s for s in sources if s["role"] == "data"]
    return data, dbs


def cmd_start(args):
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    srcs = scan(args.root)
    case = load_json(args.case)
    task_text = read_text(args.task)
    case_id = None
    contract = None
    if isinstance(case, dict):
        case_id = case.get("case_id") or case.get("id")
        contract = case.get("output_contract", case.get("outputs"))
    data_files, db_files = find_data(srcs)
    data_choice = None
    if db_files:
        data_choice = {"path": db_files[0]["path"], "kind": "database"}
    elif data_files:
        data_choice = {"path": data_files[0]["path"], "kind": "data"}

    brief = {"case_id": case_id, "task_text": task_text[:6000],
             "output_contract": contract, "sources": srcs,
             "data_files": [s["rel"] for s in data_files],
             "db_files": [s["rel"] for s in db_files],
             "data_choice": data_choice}
    with open(os.path.join(args.work, "brief.md"), "w", encoding="utf-8") as f:
        f.write(f"# case brief\ncase_id: {case_id}\n\n## task\n{task_text[:4000]}\n\n")
        f.write("## contract\n" + json.dumps(contract, ensure_ascii=False, indent=2) + "\n\n")
        f.write("## data\n" + json.dumps(data_choice, ensure_ascii=False, indent=2) + "\n\n")
        f.write("## materials\n")
        for s in srcs:
            f.write(f"- [{s['role']}] {s['rel']} ({s['bytes']} bytes)\n")

    result = {"case_id": case_id, "status": "partial",
              "status_reason": "start: 已扫描输入，绘图待完成",
              "artifacts": {}, "sources": [], "uncertainty": [],
              "change_records": [], "human_confirm": [], "contract_answers": {},
              "contract_coverage": {"present": [], "missing": []},
              "verification": [],
              "run_meta": {"skill": "scientific-data-visualization",
                           "data_choice": data_choice,
                           "note": "自动骨架；请按 SKILL.md 完成绘图后更新"}}
    _write_result(args.out, result)
    with open(os.path.join(args.work, "sources.json"), "w", encoding="utf-8") as f:
        json.dump(srcs, f, indent=2, ensure_ascii=False)
    print(json.dumps({"status": "started", "case_id": case_id,
                      "data_choice": data_choice,
                      "result": os.path.join(args.out, "result.json")},
                     ensure_ascii=False, indent=2))
    return 0


def _contract_fields(contract):
    if contract is None:
        return []
    if isinstance(contract, dict):
        if "fields" in contract and isinstance(contract["fields"], list):
            return [f if isinstance(f, str) else f.get("name", str(f))
                    for f in contract["fields"]]
        return list(contract.keys())
    if isinstance(contract, list):
        return [f if isinstance(f, str) else f.get("name", str(f))
                for f in contract]
    return []


def _autofill_contract(result, case, payload):
    """Fill obvious contract fields from the produced figures/caption."""
    if not isinstance(case, dict):
        return
    fields = _contract_fields(case.get("output_contract", case.get("outputs")))
    figures = payload.get("figures", []) or []
    caption = payload.get("caption", "")
    answers = result.setdefault("contract_answers", {})
    for f in fields:
        key = f.lower()
        if key in ("case_id",):
            continue
        if any(k in key for k in ("caption", "legend", "图注", "标题")):
            if not answers.get(f):
                answers[f] = caption
        elif any(k in key for k in ("figure", "fig", "plot", "chart", "image",
                                    "png", "pdf", "图", "绘图")):
            if not answers.get(f):
                answers[f] = figures[0] if len(figures) == 1 else figures


def cmd_plot(args):
    srcs = scan(args.root)
    data_files, db_files = find_data(srcs)
    if db_files:
        path, kind = db_files[0]["path"], "db"
    elif data_files:
        path, kind = data_files[0]["path"], "data"
    else:
        _set_status(args.out, "failed", "未找到可用数据文件")
        return 3

    cmd = [sys.executable, os.path.join(SKILL_DIR, "scripts", "plot.py"),
           "--out", args.out, "--error-bar", args.error_bar,
           "--width", str(args.width), "--fmt", args.fmt]
    if kind == "db":
        cmd += ["--db", path]
        if args.table:
            cmd += ["--table", args.table]
    else:
        cmd += ["--data", path]
    if args.chart:
        cmd += ["--chart", args.chart]
    if args.x:
        cmd += ["--x", args.x]
    if args.y:
        cmd += ["--y", args.y]
    if args.group:
        cmd += ["--group", args.group]
    if args.hue:
        cmd += ["--hue", args.hue]
    if args.title:
        cmd += ["--title", args.title]
    if args.ylabel:
        cmd += ["--ylabel", args.ylabel]

    r = subprocess.run(cmd)
    payload = load_json(os.path.join(args.out, "plot_result.json"))
    result = load_json(os.path.join(args.out, "result.json")) or {}
    if isinstance(result, dict) and isinstance(payload, dict):
        for k in ("status", "status_reason", "figures", "caption", "chart",
                  "chart_reason", "field_dictionary", "group_summary",
                  "significance", "export"):
            if k in payload and payload[k] is not None:
                result[k] = payload[k]
        result["cleaning"] = payload.get("cleaning", [])
        result["artifacts"] = {"figures": payload.get("figures", []),
                               "caption": os.path.join(args.out, "caption.txt"),
                               "result": os.path.join(args.out, "plot_result.json")}
        result.setdefault("run_meta", {})["plot_exit_code"] = r.returncode
        _autofill_contract(result, load_json(args.case), payload)
        _write_result(args.out, result)
    print(json.dumps({"status": "plotted", "exit_code": r.returncode,
                      "result": os.path.join(args.out, "result.json")},
                     ensure_ascii=False, indent=2))
    return 0 if r.returncode == 0 else 2


def cmd_finalize(args):
    result_path = os.path.join(args.out, "result.json")
    r = subprocess.run(
        [sys.executable, os.path.join(SKILL_DIR, "scripts", "check_result_contract.py"),
         "--case", args.case, "--result", result_path, "--check-files"],
        capture_output=True, text=True, errors="replace")
    report = r.stdout.strip()
    result = load_json(result_path) or {}
    cov = result.setdefault("contract_coverage", {})
    if report:
        try:
            cov["check"] = json.loads(report)
        except Exception:  # noqa: BLE001
            cov["check"] = {"raw": report}
    result.setdefault("run_meta", {})["finalize_exit_code"] = r.returncode
    _write_result(args.out, result)
    print(report)
    return 0


def _set_status(out, status, reason):
    result = load_json(os.path.join(out, "result.json")) or {}
    result["status"] = status
    result["status_reason"] = reason
    _write_result(out, result)


def _write_result(out, result):
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("start", "plot", "finalize"):
        sp = sub.add_parser(name)
        sp.add_argument("--case", default="/input/case.json")
        sp.add_argument("--task", default="/input/task.md")
        sp.add_argument("--root", default="/input")
        sp.add_argument("--work", default="/app/work")
        sp.add_argument("--out", default="/app/output")
        if name == "plot":
            sp.add_argument("--table")
            sp.add_argument("--chart")
            sp.add_argument("--x")
            sp.add_argument("--y")
            sp.add_argument("--group")
            sp.add_argument("--hue")
            sp.add_argument("--title")
            sp.add_argument("--ylabel")
            sp.add_argument("--error-bar", default="sd")
            sp.add_argument("--width", type=float, default=89.0)
            sp.add_argument("--fmt", default="pdf,png")
    args = ap.parse_args()
    if args.cmd == "start":
        return cmd_start(args)
    if args.cmd == "plot":
        return cmd_plot(args)
    return cmd_finalize(args)


if __name__ == "__main__":
    sys.exit(main())
