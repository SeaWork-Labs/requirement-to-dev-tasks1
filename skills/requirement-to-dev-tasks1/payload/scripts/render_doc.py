# -*- coding: utf-8 -*-
"""把任务拆解 IR 渲染成面向研发/测试/产品的 Markdown 文档。

七段式输出，对应需求方要求的：需求摘要、影响范围、任务清单、任务优先级、
风险点、待确认问题、验收建议。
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
RISK_CAT = {"compatibility": "兼容性", "performance": "性能", "security": "安全",
            "data_consistency": "数据一致性", "legacy_conflict": "历史逻辑冲突",
            "external_dep": "外部依赖", "ops_release": "运维与发布"}
LEVEL_NAME = {"high": "高", "medium": "中", "low": "低"}
ACCEPT_NAME = {"main": "主要测试场景", "boundary": "边界场景",
               "exception": "异常场景", "regression": "回归范围"}
SCOPE_NAME = [("ends", "端"), ("services", "服务/模块"), ("apis", "接口"),
              ("databases", "数据库/存储"), ("configs", "配置项"),
              ("permissions", "权限"), ("scheduled_jobs", "定时任务/异步任务"),
              ("external_deps", "外部依赖")]


def cell(v):
    if v is None or v == "":
        return "—"
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, list):
        return "、".join(str(x) for x in v) if v else "—"
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def fmt_scope_item(key, v):
    if key == "apis" and isinstance(v, dict):
        return "%s %s（%s）" % (v.get("method", ""), v.get("path", ""),
                               {"new": "新增", "modify": "变更",
                                "deprecate": "下线"}.get(v.get("change_type"), v.get("change_type", "")))
    if key == "databases" and isinstance(v, dict):
        ch = {"new_table": "新增表", "add_column": "加字段", "modify_column": "改字段",
              "index": "索引", "migration": "数据迁移", "new_bucket": "新存储"}
        return "%s（%s）" % (v.get("target", ""), ch.get(v.get("change"), v.get("change", "")))
    return cell(v)


def render(ir):
    meta = ir.get("meta") or {}
    tasks = ir.get("tasks") or []
    lines = []
    lines.append("# %s · 研发任务拆解" % (meta.get("requirement_title") or "需求"))
    lines.append("")
    lines.append("> 需求类型：%s　|　拆解日期：%s　|　材料来源：%s"
                 % (cell(meta.get("requirement_type")), cell(meta.get("date")),
                    "、".join(meta.get("source_files") or []) or "—"))
    lines.append("")

    # 一、需求摘要
    s = ir.get("summary") or {}
    lines.append("## 一、需求摘要")
    lines.append("")
    lines.append("**要解决什么问题**：%s" % cell(s.get("problem")))
    lines.append("")
    lines.append("**交付目标**：%s" % cell(s.get("goal")))
    lines.append("")
    if s.get("key_changes"):
        lines.append("**关键改动点**：")
        for k in s["key_changes"]:
            lines.append("- %s" % k)
        lines.append("")
    if s.get("non_goal"):
        lines.append("**本次不做（非目标）**：")
        for k in s["non_goal"]:
            lines.append("- %s" % k)
        lines.append("")

    # 二、影响范围
    sc = ir.get("impact_scope") or {}
    lines.append("## 二、影响范围")
    lines.append("")
    lines.append("| 维度 | 影响内容 |")
    lines.append("|---|---|")
    for key, name in SCOPE_NAME:
        vals = sc.get(key) or []
        if not vals:
            lines.append("| %s | — |" % name)
            continue
        lines.append("| %s | %s |" % (name, "<br>".join(fmt_scope_item(key, v) for v in vals)))
    lines.append("")

    # 三、任务清单
    lines.append("## 三、任务清单")
    lines.append("")
    total = sum(t.get("estimate_days") or 0 for t in tasks if L._is_num(t.get("estimate_days")))
    lines.append("共 %d 条任务，合计 **%.1f 人日**。" % (len(tasks), total))
    lines.append("")
    for code in L.DIMENSIONS:
        ts = [t for t in tasks if t.get("dimension") == code]
        if not ts:
            continue
        days = sum(t.get("estimate_days") or 0 for t in ts if L._is_num(t.get("estimate_days")))
        lines.append("### %s（%d 条 / %.1f 人日）" % (DIM_NAME[code], len(ts), days))
        lines.append("")
        lines.append("| ID | 任务 | 负责人 | 优先级 | 人日 | 依赖 | 可并行 | 验收用例 | 交付物 |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for t in ts:
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |"
                         % (cell(t.get("id")), cell(t.get("title")), cell(t.get("owner_role")),
                            cell(t.get("priority")), cell(t.get("estimate_days")),
                            cell(t.get("depends_on")),
                            "是" if t.get("parallelizable") else "否",
                            cell(t.get("acceptance_refs")), cell(t.get("deliverable"))))
        lines.append("")
        for t in ts:
            if t.get("description"):
                lines.append("- **%s** %s：%s" % (cell(t.get("id")), cell(t.get("title")),
                                                 cell(t.get("description"))))
        lines.append("")

    # 四、优先级
    lines.append("## 四、任务优先级")
    lines.append("")
    lines.append("| 优先级 | 含义 | 任务数 | 人日 | 任务 |")
    lines.append("|---|---|---|---|---|")
    for p in L.PRIORITIES:
        ts = [t for t in tasks if t.get("priority") == p]
        if not ts:
            continue
        days = sum(t.get("estimate_days") or 0 for t in ts if L._is_num(t.get("estimate_days")))
        lines.append("| **%s** | %s | %d | %.1f | %s |"
                     % (p, PRIO_NAME[p], len(ts), days,
                        "、".join(cell(t.get("id")) for t in ts)))
    lines.append("")
    lines.append("> P0 缺失则需求无法交付；P2 可后置到下个迭代，但必须显式列出不得遗漏。")
    lines.append("")

    # 五、风险点
    risks = ir.get("risks") or []
    lines.append("## 五、风险点")
    lines.append("")
    lines.append("| ID | 类别 | 等级 | 风险 | 触发后影响 | 缓解措施 | 关联任务 |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in risks:
        lines.append("| %s | %s | %s | %s | %s | %s | %s |"
                     % (cell(r.get("id")), RISK_CAT.get(r.get("category"), cell(r.get("category"))),
                        LEVEL_NAME.get(r.get("level"), cell(r.get("level"))),
                        cell(r.get("description")), cell(r.get("impact")),
                        cell(r.get("mitigation")), cell(r.get("related_tasks"))))
    lines.append("")

    # 六、待确认问题
    qs = ir.get("open_questions") or []
    lines.append("## 六、待确认问题")
    lines.append("")
    lines.append("| ID | 待确认事项 | 询问对象 | 阻塞开工 | 影响任务 |")
    lines.append("|---|---|---|---|---|")
    for q in qs:
        lines.append("| %s | %s | %s | %s | %s |"
                     % (cell(q.get("id")), cell(q.get("question")), cell(q.get("ask_to")),
                        "**是**" if q.get("blocking") else "否", cell(q.get("affects"))))
    lines.append("")
    blocking = [q for q in qs if q.get("blocking")]
    if blocking:
        lines.append("> ⚠️ 有 %d 项阻塞开工，建议评审会上逐条定论后再进入排期。" % len(blocking))
        lines.append("")

    # 七、验收建议
    acs = ir.get("acceptance") or []
    lines.append("## 七、验收建议")
    lines.append("")
    for t in L.ACCEPT_TYPES:
        group = [a for a in acs if a.get("type") == t]
        if not group:
            continue
        lines.append("### %s" % ACCEPT_NAME[t])
        lines.append("")
        lines.append("| ID | 场景 | 操作步骤 | 预期结果 |")
        lines.append("|---|---|---|---|")
        for a in group:
            lines.append("| %s | %s | %s | %s |"
                         % (cell(a.get("id")), cell(a.get("scenario")),
                            cell(a.get("steps")), cell(a.get("expected"))))
        lines.append("")

    # 附：排期建议
    batches, cyclic = L.critical_path(tasks)
    lines.append("## 附：排期建议")
    lines.append("")
    if cyclic:
        lines.append("> ⚠️ 依赖存在环，请先修正后再排期。")
    else:
        for i, b in enumerate(batches, 1):
            ts = [t for t in tasks if t.get("id") in b]
            days = sum(t.get("estimate_days") or 0 for t in ts if L._is_num(t.get("estimate_days")))
            lines.append("%d. **批次 %d**（%.1f 人日）：%s"
                         % (i, i, days, "、".join(cell(t.get("id")) for t in ts)))
        parallel = [t for t in tasks if t.get("parallelizable")]
        if parallel:
            lines.append("")
            lines.append("可并行推进的任务共 %d 条：%s"
                         % (len(parallel), "、".join(cell(t.get("id")) for t in parallel)))
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="渲染研发任务拆解 Markdown 文档")
    ap.add_argument("--ir", required=True, help="任务拆解 IR（JSON）")
    ap.add_argument("--output", required=True, help="Markdown 输出路径")
    args = ap.parse_args()
    ir = L.load_ir(args.ir)
    text = render(ir)
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(text)
    print("已生成文档：%s（%d 字符）" % (os.path.abspath(args.output), len(text)))


if __name__ == "__main__":
    main()
