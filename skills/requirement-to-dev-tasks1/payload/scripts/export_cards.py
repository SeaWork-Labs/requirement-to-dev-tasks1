# -*- coding: utf-8 -*-
"""把任务清单导出为可直接导入 Jira / Tapd / 禅道的建卡文件。

任务清单「可直接作为评审、排期或建卡的基础材料」（验收标准 6）就靠这一步落地。
输出：CSV（UTF-8-BOM，Excel 直接打开不乱码）+ JSON（含依赖与批次，供脚本化导入）。
"""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_task as L  # noqa: E402

DIM_NAME = {"frontend": "前端", "backend": "后端", "data": "数据",
            "integration": "联调", "test": "测试", "release": "发布"}
PRIO_NAME = {"P0": "核心链路", "P1": "辅助能力", "P2": "可后置优化"}

CSV_COLUMNS = ["需求标题", "任务ID", "任务标题", "模块维度", "优先级", "优先级说明",
               "预估人日", "依赖任务", "可并行", "负责人角色", "关联验收用例",
               "交付物", "任务描述", "批次"]


def build_rows(ir):
    meta = ir.get("meta") or {}
    title = meta.get("requirement_title") or ""
    tasks = ir.get("tasks") or []
    batches, _ = L.critical_path(tasks)
    batch_of = {}
    for i, b in enumerate(batches, 1):
        for tid in b:
            batch_of[tid] = i
    rows = []
    for t in tasks:
        rows.append({
            "需求标题": title,
            "任务ID": t.get("id") or "",
            "任务标题": t.get("title") or "",
            "模块维度": DIM_NAME.get(t.get("dimension"), t.get("dimension") or ""),
            "优先级": t.get("priority") or "",
            "优先级说明": PRIO_NAME.get(t.get("priority"), ""),
            "预估人日": t.get("estimate_days") if L._is_num(t.get("estimate_days")) else "",
            "依赖任务": "、".join(t.get("depends_on") or []),
            "可并行": "是" if t.get("parallelizable") else "否",
            "负责人角色": t.get("owner_role") or "",
            "关联验收用例": "、".join(t.get("acceptance_refs") or []),
            "交付物": t.get("deliverable") or "",
            "任务描述": t.get("description") or "",
            "批次": batch_of.get(t.get("id"), ""),
        })
    return rows


def write_csv(rows, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def write_json(ir, path):
    meta = ir.get("meta") or {}
    tasks = ir.get("tasks") or []
    batches, cyclic = L.critical_path(tasks)
    payload = {
        "epic": {
            "title": meta.get("requirement_title"),
            "type": meta.get("requirement_type"),
            "source_files": meta.get("source_files") or [],
            "total_estimate_days": round(
                sum(t.get("estimate_days") or 0 for t in tasks
                    if L._is_num(t.get("estimate_days"))), 1),
        },
        "cards": [
            {
                "id": t.get("id"),
                "title": t.get("title"),
                "dimension": t.get("dimension"),
                "priority": t.get("priority"),
                "estimate_days": t.get("estimate_days"),
                "depends_on": t.get("depends_on") or [],
                "parallelizable": t.get("parallelizable"),
                "owner_role": t.get("owner_role"),
                "acceptance_refs": t.get("acceptance_refs") or [],
                "deliverable": t.get("deliverable"),
                "description": t.get("description"),
            }
            for t in tasks
        ],
        "batches": batches,
        "has_cycle": cyclic,
    }
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return payload


def main():
    ap = argparse.ArgumentParser(description="导出建卡 CSV / JSON")
    ap.add_argument("--ir", required=True, help="任务拆解 IR（JSON）")
    ap.add_argument("--csv", help="CSV 输出路径")
    ap.add_argument("--json", dest="json_out", help="JSON 输出路径")
    args = ap.parse_args()
    ir = L.load_ir(args.ir)
    rows = build_rows(ir)
    if args.csv:
        write_csv(rows, args.csv)
        print("已导出建卡 CSV：%s（%d 行）" % (os.path.abspath(args.csv), len(rows)))
    if args.json_out:
        p = write_json(ir, args.json_out)
        print("已导出建卡 JSON：%s（%d 卡 / %d 批次）"
              % (os.path.abspath(args.json_out), len(p["cards"]), len(p["batches"])))
    if not args.csv and not args.json_out:
        print("WARN 未指定输出，--csv 或 --json 至少给一个")


if __name__ == "__main__":
    main()
