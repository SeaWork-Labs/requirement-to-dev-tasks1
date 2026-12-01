# -*- coding: utf-8 -*-
"""需求拆解 IR 的加载与校验引擎。

设计边界：
- 本模块只做「结构化校验」，不做需求理解——理解由 AI 完成并写入 IR。
- 纯标准库、零第三方依赖、零网络请求。
- 校验规则全部来自 references/*.json，改规则不改代码。
"""
import json
import os
import re

SECTIONS = ["meta", "summary", "impact_scope", "tasks", "risks",
            "open_questions", "acceptance"]

DIMENSIONS = ["frontend", "backend", "data", "integration", "test", "release"]
PRIORITIES = ["P0", "P1", "P2"]
ROLES = ["前端", "后端", "数据/DBA", "测试", "运维", "架构", "产品"]
ASK_TO = ["产品", "后端", "前端", "测试", "运维", "架构"]
RISK_CATEGORIES = ["compatibility", "performance", "security", "data_consistency",
                   "legacy_conflict", "external_dep", "ops_release"]
RISK_LEVELS = ["high", "medium", "low"]
ACCEPT_TYPES = ["main", "boundary", "exception", "regression"]
REQUIREMENT_TYPES = ["feature", "change", "bugfix", "refactor", "integration"]

TITLE_VERBS = ("新增", "改造", "接入", "编写", "验证", "排查", "设计", "实现", "开发",
               "迁移", "回填", "清理", "配置", "补充", "同步", "评审", "压测", "监控",
               "拆分", "抽取", "封装", "下线", "对齐", "完善", "评估", "梳理",
               "执行", "制定", "联调", "测试", "部署", "上线", "确认", "变更", "加固",
               "回归", "灰度", "回滚", "告警", "埋点", "限流", "缓存", "重构")

WEAK_MITIGATION = ("注意", "关注", "留意", "待定", "无", "暂无", "后续", "tbd", "TBD")

ERROR, WARN, INFO = "ERROR", "WARN", "INFO"


def load_references(root):
    """加载 references/ 下的规则文件。缺失则用内置兜底，保证脚本不炸。"""
    refs = {}
    for name in ("dimension_checklist", "risk_taxonomy", "impact_scope",
                 "priority_rules", "acceptance_scenarios", "task_schema"):
        path = os.path.join(root, "references", name + ".json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                refs[name] = json.load(f)
        except Exception:
            refs[name] = {}
    return refs


def load_ir(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _text_len(s):
    return len(re.sub(r"\s+", "", s or ""))


def _flatten_text(ir):
    """把 IR 全部文本拼成一个串，用于配套项/风险的反查。"""
    return json.dumps(ir, ensure_ascii=False)


def find_cycles(tasks):
    """检测 depends_on 成环，返回环列表。"""
    graph = {t.get("id"): [d for d in (t.get("depends_on") or [])] for t in tasks}
    cycles = []
    state = {}

    def dfs(n, stack):
        state[n] = 1
        for m in graph.get(n, []):
            if m not in graph:
                continue
            if state.get(m) == 1:
                cycles.append(stack[stack.index(m):] + [m])
            elif state.get(m) is None:
                dfs(m, stack + [m])
        state[n] = 2

    for n in graph:
        if state.get(n) is None:
            dfs(n, [n])
    return cycles


def _id_set(items):
    return {i.get("id") for i in items if isinstance(i, dict) and i.get("id")}


# --------------------------------------------------------------------------
# 分段校验
# --------------------------------------------------------------------------

def check_sections(ir, issues):
    for sec in SECTIONS:
        if not ir.get(sec):
            issues.append((ERROR, "S-MISS-%s" % sec,
                           "缺失输出段：%s（七段式结构不完整，验收标准 1/5 不满足）" % sec))
    meta = ir.get("meta") or {}
    if not meta.get("requirement_title"):
        issues.append((ERROR, "S-META-TITLE", "meta.requirement_title 为空"))
    if meta.get("requirement_type") and meta["requirement_type"] not in REQUIREMENT_TYPES:
        issues.append((WARN, "S-META-TYPE",
                       "meta.requirement_type=%r 不在枚举内 %s"
                       % (meta["requirement_type"], REQUIREMENT_TYPES)))
    if not meta.get("source_files"):
        issues.append((WARN, "S-META-SRC", "未记录需求材料来源，后续追溯困难"))


def check_summary(ir, issues):
    s = ir.get("summary") or {}
    if _text_len(s.get("problem")) < 20:
        issues.append((ERROR, "S-SUM-PROBLEM",
                       "summary.problem 过短（<20 字），无法让研发快速理解要解决什么问题"))
    if not s.get("goal"):
        issues.append((WARN, "S-SUM-GOAL", "未写明可验证目标 summary.goal"))
    if not s.get("non_goal"):
        issues.append((WARN, "S-SUM-NONGOAL",
                       "未声明非目标 non_goal，容易产生范围蔓延（痛点 2）"))
    kc = s.get("key_changes") or []
    if not kc:
        issues.append((WARN, "S-SUM-CHANGES", "未列出关键改动点 key_changes"))
    elif len(kc) > 5:
        issues.append((INFO, "S-SUM-CHANGES", "key_changes 超过 5 条，建议合并同类项"))


def check_impact(ir, refs, issues):
    sc = ir.get("impact_scope") or {}
    dims = (refs.get("impact_scope") or {}).get("dimensions") or []
    filled = 0
    for d in dims:
        code, name, required = d.get("code"), d.get("name"), d.get("required")
        val = sc.get(code)
        if val:
            filled += 1
        elif required:
            issues.append((ERROR, "S-IMPACT-%s" % code.upper(),
                           "影响范围必填维度缺失：%s" % name))
    min_dim = ((refs.get("impact_scope") or {}).get("rules") or {}).get("min_dimensions_filled", 2)
    if filled < min_dim:
        issues.append((ERROR, "S-IMPACT-MIN",
                       "影响范围仅填 %d 个维度，少于下限 %d；至少要说清涉及哪些服务与接口"
                       % (filled, min_dim)))
    for a in sc.get("apis") or []:
        if isinstance(a, dict) and a.get("change_type") not in (None, "new", "modify", "deprecate"):
            issues.append((WARN, "S-IMPACT-API",
                           "接口 %s 的 change_type=%r 不在 new/modify/deprecate 内"
                           % (a.get("path"), a.get("change_type"))))
    for db in sc.get("databases") or []:
        if isinstance(db, dict) and db.get("change") not in (
                None, "new_table", "add_column", "modify_column", "index", "migration", "new_bucket"):
            issues.append((WARN, "S-IMPACT-DB",
                           "数据变更 %s 的 change=%r 不在枚举内" % (db.get("target"), db.get("change"))))


def check_tasks(ir, refs, issues):
    tasks = ir.get("tasks") or []
    gates = (refs.get("task_schema") or {}).get("quality_gates") or {}
    pr = refs.get("priority_rules") or {}
    est = pr.get("estimate") or {}
    gran = (refs.get("dimension_checklist") or {}).get("granularity") or {}
    e_min = est.get("min", gran.get("min_estimate_days", 0.5))
    e_max = est.get("max", gran.get("max_estimate_days", 5.0))

    if len(tasks) < gates.get("min_tasks", 6):
        issues.append((ERROR, "T-COUNT",
                       "任务仅 %d 条，少于下限 %d，颗粒度不足以支撑排期"
                       % (len(tasks), gates.get("min_tasks", 6))))

    ids = _id_set(tasks)
    seen = set()
    for t in tasks:
        tid = t.get("id")
        if not tid:
            issues.append((ERROR, "T-ID", "存在无 id 的任务"))
            continue
        if tid in seen:
            issues.append((ERROR, "T-ID-DUP", "任务 id 重复：%s" % tid))
        seen.add(tid)
        if not re.match(r"^T-\d{2,}$", str(tid)):
            issues.append((WARN, "T-ID-FMT", "任务 %s 的 id 不符合 T-xx 格式" % tid))

        if t.get("dimension") not in DIMENSIONS:
            issues.append((ERROR, "T-DIM-%s" % tid,
                           "任务 %s 的 dimension=%r 不在 %s 内"
                           % (tid, t.get("dimension"), DIMENSIONS)))

        title = (t.get("title") or "").strip()
        if not title:
            issues.append((ERROR, "T-TITLE-%s" % tid, "任务 %s 缺少标题" % tid))
        elif not title.startswith(TITLE_VERBS):
            issues.append((WARN, "T-TITLE-VERB-%s" % tid,
                           "任务 %s 标题「%s」未以动作开头，建议改为新增/改造/接入/编写/验证…开头"
                           % (tid, title[:20])))

        if _text_len(t.get("description")) < 15:
            issues.append((WARN, "T-DESC-%s" % tid,
                           "任务 %s 描述过短（<15 字），接手人不熟悉模块时仍需反复确认（痛点 4）" % tid))
        if not t.get("deliverable"):
            issues.append((ERROR, "T-DELIVER-%s" % tid,
                           "任务 %s 未写明交付物，无法判断完成标准" % tid))

        if t.get("priority") not in PRIORITIES:
            issues.append((ERROR, "T-PRIO-%s" % tid,
                           "任务 %s 的 priority=%r 不在 P0/P1/P2 内" % (tid, t.get("priority"))))

        ed = t.get("estimate_days")
        if not _is_num(ed):
            issues.append((ERROR, "T-EST-%s" % tid, "任务 %s 缺少数值型 estimate_days" % tid))
        elif ed < e_min or ed > e_max:
            issues.append((ERROR, "T-EST-RANGE-%s" % tid,
                           "任务 %s 预估 %.1f 人日，超出合理区间 %.1f~%.1f%s"
                           % (tid, ed, e_min, e_max,
                              "——过粗需再拆" if ed > e_max else "——过细建议合并")))
        elif abs(ed * 2 - round(ed * 2)) > 1e-9:
            issues.append((WARN, "T-EST-STEP-%s" % tid,
                           "任务 %s 预估 %.1f 人日，建议按 0.5 步长取整" % (tid, ed)))

        for d in t.get("depends_on") or []:
            if d == tid:
                issues.append((ERROR, "T-DEP-SELF-%s" % tid, "任务 %s 自依赖" % tid))
            elif d not in ids:
                issues.append((ERROR, "T-DEP-MISS-%s" % tid,
                               "任务 %s 依赖了不存在的任务 %s" % (tid, d)))
        if not isinstance(t.get("parallelizable"), bool):
            issues.append((WARN, "T-PARALLEL-%s" % tid,
                           "任务 %s 未标注 parallelizable，排期时无法判断是否可并行" % tid))
        if t.get("owner_role") and t.get("owner_role") not in ROLES:
            issues.append((WARN, "T-ROLE-%s" % tid,
                           "任务 %s 的 owner_role=%r 不在建议角色内 %s"
                           % (tid, t.get("owner_role"), ROLES)))

    for tid, cyc in [(c[0], c) for c in find_cycles(tasks)]:
        issues.append((ERROR, "T-CYCLE", "任务依赖成环：%s" % " → ".join(cyc)))

    p0 = [t for t in tasks if t.get("priority") == "P0"]
    if not p0:
        issues.append((ERROR, "T-P0", "没有任何 P0 任务，说明未识别核心链路（验收标准 4）"))
    elif tasks and len(p0) / float(len(tasks)) > pr.get("rules", {}).get("p0_max_ratio", 0.6):
        issues.append((WARN, "T-P0-RATIO",
                       "P0 占比 %.0f%% 偏高，等于没有优先级，建议重新评估"
                       % (100.0 * len(p0) / len(tasks))))

    _check_dimension_coverage(ir, refs, tasks, issues)


def _check_dimension_coverage(ir, refs, tasks, issues):
    """维度覆盖：test/release 必填；其余缺失需在 meta.not_applicable_dimensions 说明。"""
    meta = ir.get("meta") or {}
    na = meta.get("not_applicable_dimensions") or {}
    checklist = (refs.get("dimension_checklist") or {}).get("dimensions") or []
    present = {t.get("dimension") for t in tasks}
    for d in checklist:
        code, name, required = d.get("code"), d.get("name"), d.get("required")
        if code in present:
            continue
        if required:
            issues.append((ERROR, "T-DIM-MISS-%s" % code.upper(),
                           "缺少 %s 维度任务：%s（验收标准 3 要求覆盖）" % (name, d.get("required_reason", ""))))
        elif code not in na:
            issues.append((WARN, "T-DIM-NA-%s" % code.upper(),
                           "无 %s 维度任务且未说明不适用原因，请在 meta.not_applicable_dimensions 中声明" % name))


def check_risks(ir, refs, source_text, issues):
    risks = ir.get("risks") or []
    tax = refs.get("risk_taxonomy") or {}
    rules = tax.get("rules") or {}
    if len(risks) < rules.get("min_risks", 3):
        issues.append((ERROR, "R-COUNT",
                       "风险仅 %d 条，少于下限 %d，未识别主要风险点（验收标准 4）"
                       % (len(risks), rules.get("min_risks", 3))))
    cats = {}
    for r in risks:
        rid = r.get("id")
        c = r.get("category")
        if c and c not in RISK_CATEGORIES:
            issues.append((WARN, "R-CAT-%s" % rid,
                           "风险 %s 的 category=%r 不在 %s 内" % (rid, c, RISK_CATEGORIES)))
        if c:
            cats[c] = cats.get(c, 0) + 1
        if r.get("level") not in RISK_LEVELS:
            issues.append((WARN, "R-LEVEL-%s" % rid,
                           "风险 %s 的 level=%r 不在 high/medium/low 内" % (rid, r.get("level"))))
        mit = (r.get("mitigation") or "").strip()
        if not mit:
            issues.append((ERROR, "R-MIT-%s" % rid, "风险 %s 未写缓解措施" % rid))
        elif mit in WEAK_MITIGATION or _text_len(mit) < 8:
            issues.append((ERROR, "R-MIT-WEAK-%s" % rid,
                           "风险 %s 的缓解措施「%s」是空话，必须写清具体怎么做" % (rid, mit)))
        if not r.get("impact"):
            issues.append((WARN, "R-IMPACT-%s" % rid, "风险 %s 未写明触发后的影响" % rid))

    task_ids = _id_set(ir.get("tasks") or [])
    for r in risks:
        for tid in r.get("related_tasks") or []:
            if tid not in task_ids:
                issues.append((ERROR, "R-REF-%s" % r.get("id"),
                               "风险 %s 关联了不存在的任务 %s" % (r.get("id"), tid)))

    # 反向反查：原文命中风险关键词但该类别无条目 → 判遗漏
    hay = (source_text or "") + " " + _flatten_text(ir)
    for c in tax.get("categories") or []:
        code = c.get("code")
        if code in cats:
            continue
        hits = [k for k in (c.get("keywords") or []) if k and k in hay]
        if hits:
            sev = ERROR if c.get("severity_when_missing") == "error" else WARN
            issues.append((sev, "R-MISS-%s" % code.upper(),
                           "需求文本命中「%s」风险关键词 %s，但风险清单中没有 %s 类风险"
                           % (c.get("name"), hits[:3], c.get("name"))))

    if rules.get("min_high_risk_note") and ("security" in cats or "data_consistency" in cats):
        if not any(r.get("level") == "high" for r in risks):
            issues.append((WARN, "R-HIGH",
                           "涉及安全/数据一致性但无 high 级风险，建议重新评估严重度"))


def check_questions(ir, issues):
    qs = ir.get("open_questions") or []
    if len(qs) < 3:
        issues.append((ERROR, "Q-COUNT",
                       "待确认问题仅 %d 条，少于下限 3，未识别主要依赖项与待确认事项（验收标准 4）" % len(qs)))
    for q in qs:
        qid = q.get("id")
        if not q.get("question"):
            issues.append((ERROR, "Q-EMPTY-%s" % qid, "待确认问题 %s 内容为空" % qid))
        if q.get("ask_to") and q.get("ask_to") not in ASK_TO:
            issues.append((WARN, "Q-ASK-%s" % qid,
                           "问题 %s 的 ask_to=%r 不在 %s 内" % (qid, q.get("ask_to"), ASK_TO)))
        if not isinstance(q.get("blocking"), bool):
            issues.append((WARN, "Q-BLOCK-%s" % qid,
                           "问题 %s 未标注 blocking，评审时无法判断是否阻塞开工" % qid))
    tid_set = _id_set(ir.get("tasks") or [])
    for q in qs:
        for tid in q.get("affects") or []:
            if tid not in tid_set:
                issues.append((ERROR, "Q-REF-%s" % q.get("id"),
                               "问题 %s 关联了不存在的任务 %s" % (q.get("id"), tid)))


def check_acceptance(ir, refs, issues):
    acs = ir.get("acceptance") or []
    spec = refs.get("acceptance_scenarios") or {}
    rules = spec.get("rules") or {}
    if len(acs) < rules.get("min_total", 6):
        issues.append((ERROR, "A-COUNT",
                       "验收场景仅 %d 条，少于下限 %d" % (len(acs), rules.get("min_total", 6))))
    ac_ids = _id_set(acs)
    counts = {}
    for a in acs:
        t = a.get("type")
        if t not in ACCEPT_TYPES:
            issues.append((ERROR, "A-TYPE-%s" % a.get("id"),
                           "验收 %s 的 type=%r 不在 %s 内" % (a.get("id"), t, ACCEPT_TYPES)))
        else:
            counts[t] = counts.get(t, 0) + 1
        if not a.get("expected"):
            issues.append((ERROR, "A-EXPECTED-%s" % a.get("id"),
                           "验收 %s 未写预期结果" % a.get("id")))
    for t in spec.get("types") or []:
        code, need, mn = t.get("code"), t.get("required"), t.get("min_count", 1)
        if need and counts.get(code, 0) < mn:
            issues.append((ERROR, "A-MISS-%s" % code.upper(),
                           "缺少「%s」类验收场景（至少 %d 条）" % (t.get("name"), mn)))
    tid_set = _id_set(ir.get("tasks") or [])
    for t in ir.get("tasks") or []:
        for ref in t.get("acceptance_refs") or []:
            if ref not in ac_ids:
                issues.append((ERROR, "A-REF-%s" % t.get("id"),
                               "任务 %s 引用了不存在的验收场景 %s" % (t.get("id"), ref)))
    if tid_set and not any(t.get("acceptance_refs") for t in ir.get("tasks") or []):
        issues.append((WARN, "A-REF-EMPTY", "没有任何任务关联验收场景，任务↔验收无法追溯"))


def check_trap_items(ir, refs, source_text, issues):
    """配套工作反查：直击痛点 3「只关注主流程，忽略配置/存量数据/灰度/监控等配套」。"""
    traps = (refs.get("dimension_checklist") or {}).get("trap_items") or []
    hay = (source_text or "") + " " + _flatten_text(ir)
    task_text = json.dumps(ir.get("tasks") or [], ensure_ascii=False)
    missing = []
    for tp in traps:
        hits = [k for k in (tp.get("keywords") or []) if k and k in hay]
        if not hits:
            continue
        cover = [k for k in (tp.get("keywords") or []) if k and k in task_text]
        if not cover:
            missing.append((tp, hits[:2]))
    if missing:
        names = "、".join(t.get("name") for t, _ in missing)
        issues.append((WARN, "TRAP-MISS",
                       "需求涉及但任务清单未体现的配套工作：%s。共 %d 项，逐项确认是否真的不需要。"
                       % (names, len(missing))))
    return missing


# --------------------------------------------------------------------------

def validate(ir, refs, source_text=None):
    """返回 (issues, missing_traps)。issues 为 (level, code, message) 列表。"""
    issues = []
    check_sections(ir, issues)
    check_summary(ir, issues)
    check_impact(ir, refs, issues)
    check_tasks(ir, refs, issues)
    check_risks(ir, refs, source_text, issues)
    check_questions(ir, issues)
    check_acceptance(ir, refs, issues)
    missing = check_trap_items(ir, refs, source_text, issues)
    return issues, missing


def summarize(ir, issues):
    tasks = ir.get("tasks") or []
    by_prio, by_dim = {}, {}
    for t in tasks:
        by_prio[t.get("priority")] = by_prio.get(t.get("priority"), 0) + 1
        by_dim[t.get("dimension")] = by_dim.get(t.get("dimension"), 0) + 1
    total_days = sum(t.get("estimate_days") or 0 for t in tasks if _is_num(t.get("estimate_days")))
    return {
        "task_count": len(tasks),
        "total_estimate_days": round(total_days, 1),
        "by_priority": {k: by_prio.get(k, 0) for k in PRIORITIES if by_prio.get(k)},
        "by_dimension": by_dim,
        "risk_count": len(ir.get("risks") or []),
        "question_count": len(ir.get("open_questions") or []),
        "acceptance_count": len(ir.get("acceptance") or []),
        "error_count": sum(1 for i in issues if i[0] == ERROR),
        "warn_count": sum(1 for i in issues if i[0] == WARN),
    }


def critical_path(tasks):
    """按依赖拓扑排序，返回 (分层批次, 是否成环)。"""
    ids = _id_set(tasks)
    deps = {t.get("id"): set(d for d in (t.get("depends_on") or []) if d in ids) for t in tasks}
    remain, done, batches = set(ids), set(), []
    while remain:
        batch = sorted(n for n in remain if deps[n] <= done)
        if not batch:
            return batches, True
        batches.append(batch)
        done |= set(batch)
        remain -= set(batch)
    return batches, False
