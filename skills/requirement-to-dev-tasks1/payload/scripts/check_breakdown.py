# -*- coding: utf-8 -*-
"""研发任务拆解验收自检。

把验收标准 1-7 落成可执行断言：
  1 需求概括准确      → summary.problem 长度与 non_goal 检查
  2 任务颗粒度可排期  → 任务数、人日区间、交付物、标题动作化
  3 覆盖关键环节      → 六维度覆盖度（test/release 强制）
  4 识别依赖/风险/待确认 → 风险数、反向风险反查、待确认问题数
  5 结构清晰          → 七段式完整性
  6 可直接建卡        → 依赖无环、引用可解析、导出字段齐备
  7 减少遗漏          → 配套工作反查（配置/存量数据/灰度/监控/回滚…）
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_task as L  # noqa: E402

DIM_NAME = {"frontend": "前端", "backend": "后端", "data": "数据",
            "integration": "联调", "test": "测试", "release": "发布"}
PRIO_NAME = {"P0": "核心链路", "P1": "辅助能力", "P2": "可后置优化"}


def build_report(ir, refs, issues, missing_traps, source_used):
    st = L.summarize(ir, issues)
    tasks = ir.get("tasks") or []
    batches, cyclic = L.critical_path(tasks)
    lines = []
    lines.append("# 研发任务拆解 · 核验报告")
    lines.append("")
    meta = ir.get("meta") or {}
    lines.append("- 需求：%s" % (meta.get("requirement_title") or "—"))
    lines.append("- 需求类型：%s" % (meta.get("requirement_type") or "—"))
    lines.append("- 材料来源：%s" % ("、".join(meta.get("source_files") or []) or "—"))
    lines.append("- 需求原文反查：%s" % ("已启用" if source_used else "未提供 --source，风险/配套反查仅基于 IR"))
    lines.append("")
    lines.append("## 一、总体结论")
    lines.append("")
    verdict = "PASS" if st["error_count"] == 0 else "FAIL"
    lines.append("**%s**　ERROR %d 项 / WARN %d 项"
                 % (verdict, st["error_count"], st["warn_count"]))
    lines.append("")
    lines.append("| 指标 | 实测 | 门槛 | 结论 |")
    lines.append("|---|---|---|---|")
    rows = [
        ("任务条数", st["task_count"], "≥6", st["task_count"] >= 6),
        ("风险条数", st["risk_count"], "≥3", st["risk_count"] >= 3),
        ("待确认问题", st["question_count"], "≥3", st["question_count"] >= 3),
        ("验收场景", st["acceptance_count"], "≥6", st["acceptance_count"] >= 6),
        ("总预估（人日）", st["total_estimate_days"], "—", True),
        ("依赖成环", "是" if cyclic else "否", "否", not cyclic),
    ]
    for name, val, gate, ok in rows:
        lines.append("| %s | %s | %s | %s |" % (name, val, gate, "✅" if ok else "❌"))
    lines.append("")
    lines.append("## 二、覆盖度矩阵")
    lines.append("")
    lines.append("| 维度 | 任务数 | 人日 | 是否覆盖 |")
    lines.append("|---|---|---|---|")
    for code in L.DIMENSIONS:
        ts = [t for t in tasks if t.get("dimension") == code]
        days = sum(t.get("estimate_days") or 0 for t in ts if L._is_num(t.get("estimate_days")))
        lines.append("| %s | %d | %.1f | %s |"
                     % (DIM_NAME[code], len(ts), days, "✅" if ts else "—"))
    lines.append("")
    lines.append("| 优先级 | 任务数 |")
    lines.append("|---|---|")
    for p in PRIO_NAME:
        lines.append("| %s %s | %d |" % (p, PRIO_NAME[p], st["by_priority"].get(p, 0)))
    lines.append("")
    lines.append("## 三、排期批次（按依赖拓扑）")
    lines.append("")
    if cyclic:
        lines.append("> ⚠️ 依赖存在环，无法排出批次，请先修正 `depends_on`。")
    else:
        for i, b in enumerate(batches, 1):
            names = "、".join(b)
            lines.append("%d. 批次 %d：%s" % (i, i, names))
    lines.append("")
    if missing_traps:
        lines.append("## 四、未覆盖的配套工作")
        lines.append("")
        lines.append("| 配套项 | 命中关键词 | 自检提示 |")
        lines.append("|---|---|---|")
        for tp, hits in missing_traps:
            lines.append("| %s | %s | %s |" % (tp.get("name"), "、".join(hits), tp.get("hint", "")))
        lines.append("")
    lines.append("## %s、问题清单" % ("五" if missing_traps else "四"))
    lines.append("")
    errs = [i for i in issues if i[0] == L.ERROR]
    warns = [i for i in issues if i[0] == L.WARN]
    lines.append("### ERROR（%d）" % len(errs))
    lines.append("")
    if errs:
        for lv, code, msg in errs:
            lines.append("- `%s` %s" % (code, msg))
    else:
        lines.append("- 无")
    lines.append("")
    lines.append("### WARN（%d）" % len(warns))
    lines.append("")
    if warns:
        for lv, code, msg in warns:
            lines.append("- `%s` %s" % (code, msg))
    else:
        lines.append("- 无")
    lines.append("")
    return "\n".join(lines), st, verdict


def main():
    ap = argparse.ArgumentParser(description="研发任务拆解验收自检")
    ap.add_argument("--ir", required=True, help="任务拆解 IR（JSON）")
    ap.add_argument("--source", help="需求原文文本（txt/md），用于风险与配套工作反查")
    ap.add_argument("--report", help="核验报告输出路径（Markdown）")
    ap.add_argument("--stats", help="统计结果输出路径（JSON）")
    ap.add_argument("--strict", action="store_true", help="存在 WARN 也判失败")
    args = ap.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    refs = L.load_references(root)
    try:
        ir = L.load_ir(args.ir)
    except Exception as e:
        print("ERROR 无法解析 IR：%s" % e)
        return 1

    source_text = ""
    if args.source:
        try:
            with open(args.source, "r", encoding="utf-8", errors="ignore") as f:
                source_text = f.read()
        except Exception as e:
            print("WARN 需求原文读取失败：%s" % e)

    issues, missing = L.validate(ir, refs, source_text)
    report, st, verdict = build_report(ir, refs, issues, missing, bool(source_text))

    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(report)
    if args.stats:
        with open(args.stats, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2)

    print("任务 %d 条 / 总预估 %.1f 人日 / 风险 %d / 待确认 %d / 验收 %d"
          % (st["task_count"], st["total_estimate_days"], st["risk_count"],
             st["question_count"], st["acceptance_count"]))
    print("ERROR %d　WARN %d" % (st["error_count"], st["warn_count"]))
    for lv, code, msg in issues:
        if lv == L.ERROR:
            print("  [ERROR] %s %s" % (code, msg))
    for lv, code, msg in issues:
        if lv == L.WARN:
            print("  [WARN ] %s %s" % (code, msg))
    if args.report:
        print("报告：%s" % os.path.abspath(args.report))

    if st["error_count"] > 0:
        return 1
    if args.strict and st["warn_count"] > 0:
        return 1
    print("核验结论：%s" % verdict)
    return 0


if __name__ == "__main__":
    sys.exit(main())
