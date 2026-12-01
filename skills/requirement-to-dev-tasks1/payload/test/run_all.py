# -*- coding: utf-8 -*-
"""一键验证：示例核验 → 渲染 → 建卡导出 → 坏样本拦截 → 源码零外网扫描。

正向保证「能产出合格拆解」，反向保证「不合格拆解一定被拦下」——
后者才是「相比人工拆解减少遗漏」这条验收标准的真正依据。
"""
import copy
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
SCRIPTS = os.path.join(ROOT, "scripts")
EXAMPLES = os.path.join(ROOT, "examples")
TESTDIR = os.path.dirname(os.path.abspath(__file__))

NET_PAT = re.compile(r"\brequests\b|\burllib\b|\bsocket\b|http\.client|https?://")
fails, oks = [], 0


def run(cmd, cwd=ROOT):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def expect(name, cond, detail=""):
    global oks
    if cond:
        oks += 1
        print("  [OK]   %s" % name)
    else:
        fails.append(name)
        print("  [FAIL] %s %s" % (name, detail))


def write_bad(name, mutate):
    src = json.load(open(os.path.join(EXAMPLES, "demo_ir.json"), encoding="utf-8"))
    ir = copy.deepcopy(src)
    mutate(ir)
    path = os.path.join(TESTDIR, "bad_%s.json" % name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(ir, f, ensure_ascii=False, indent=2)
    return path


print("[1/5] 示例拆解核验（期望 EXIT 0 且 ERROR/WARN 均为 0）")
rc, out = run([PY, os.path.join(SCRIPTS, "check_breakdown.py"),
               "--ir", os.path.join(EXAMPLES, "demo_ir.json"),
               "--source", os.path.join(EXAMPLES, "demo_需求原文.txt"),
               "--report", os.path.join(EXAMPLES, "demo_核验报告.md"),
               "--stats", os.path.join(EXAMPLES, "demo_stats.json")])
expect("示例核验退出码为 0", rc == 0, out[-400:])
expect("示例核验无 ERROR", "ERROR 0" in out, out[-400:])
expect("示例核验无 WARN", "WARN 0" in out, out[-400:])
expect("任务数达标（≥6）", "任务 18 条" in out, out[-300:])
expect("覆盖度：六维度均有任务",
       all(("| %s |" % d) in open(os.path.join(EXAMPLES, "demo_核验报告.md"),
                                  encoding="utf-8").read()
           for d in ["前端", "后端", "数据", "联调", "测试", "发布"]))

print("\n[2/5] 渲染与建卡导出")
doc = os.path.join(EXAMPLES, "demo_任务拆解.md")
csv = os.path.join(EXAMPLES, "demo_建卡.csv")
rc, out = run([PY, os.path.join(SCRIPTS, "render_doc.py"),
               "--ir", os.path.join(EXAMPLES, "demo_ir.json"), "--output", doc])
expect("文档渲染成功", rc == 0, out[-300:])
text = open(doc, encoding="utf-8").read()
expect("七段式结构完整",
       all(h in text for h in ["## 一、需求摘要", "## 二、影响范围", "## 三、任务清单",
                               "## 四、任务优先级", "## 五、风险点", "## 六、待确认问题",
                               "## 七、验收建议"]))
expect("任务表含优先级/人日/负责人/验收列",
       all(c in text for c in ["| 优先级 |", "| 人日 |", "| 负责人 |", "| 验收用例 |"]))
rc, out = run([PY, os.path.join(SCRIPTS, "export_cards.py"),
               "--ir", os.path.join(EXAMPLES, "demo_ir.json"),
               "--csv", csv, "--json", os.path.join(EXAMPLES, "demo_建卡.json")])
expect("建卡导出成功", rc == 0, out[-300:])
lines = [l for l in open(csv, encoding="utf-8-sig").read().splitlines() if l.strip()]
expect("CSV 行数 = 表头 + 18 条任务", len(lines) == 19, "实际 %d" % len(lines))
expect("CSV 含依赖与可并行列", "依赖任务" in lines[0] and "可并行" in lines[0])

print("\n[3/5] 坏样本拦截（每一步都必须 EXIT 1，否则检查器形同虚设）")


def drop_dimension(dim):
    def f(ir):
        ir["tasks"] = [t for t in ir["tasks"] if t.get("dimension") != dim]
    return f


cases = [
    ("no_test_dim", drop_dimension("test"), "删除测试维度任务"),
    ("no_release_dim", drop_dimension("release"), "删除发布维度任务"),
    ("no_risk", lambda ir: ir.update({"risks": []}), "清空风险清单"),
    ("weak_mitigation", lambda ir: ir["risks"].__setitem__(
        0, dict(ir["risks"][0], mitigation="注意")), "缓解措施写「注意」"),
    ("cycle", lambda ir: (ir["tasks"][0].update({"depends_on": ["T-06"]}),
                          ir["tasks"][5].update({"depends_on": ["T-01"]})), "制造依赖环"),
    ("zero_estimate", lambda ir: ir["tasks"][0].update({"estimate_days": 0}), "人日填 0"),
    ("huge_estimate", lambda ir: ir["tasks"][0].update({"estimate_days": 20}), "人日填 20（颗粒度过粗）"),
    ("no_deliverable", lambda ir: ir["tasks"][0].update({"deliverable": ""}), "交付物留空"),
    ("bad_ref", lambda ir: ir["tasks"][0].update({"acceptance_refs": ["AC-99"]}),
     "引用不存在的验收场景"),
    ("few_questions", lambda ir: ir.update({"open_questions": ir["open_questions"][:1]}),
     "待确认问题只留 1 条"),
    ("no_acceptance_types", lambda ir: ir.update(
        {"acceptance": [a for a in ir["acceptance"] if a.get("type") == "main"]}),
     "只保留主流程验收，删掉边界/异常/回归"),
    ("bad_priority", lambda ir: ir["tasks"][0].update({"priority": "P9"}), "优先级填非法值"),
]
for name, mutate, desc in cases:
    path = write_bad(name, mutate)
    rc, out = run([PY, os.path.join(SCRIPTS, "check_breakdown.py"), "--ir", path])
    expect("拦截：%s" % desc, rc == 1, "退出码 %d" % rc)

print("\n[4/5] 配套工作反查（痛点 3：漏掉配置/存量/灰度/监控等配套）")
src = open(os.path.join(EXAMPLES, "demo_需求原文.txt"), encoding="utf-8").read()
ir = json.load(open(os.path.join(EXAMPLES, "demo_ir.json"), encoding="utf-8"))
# 抽掉所有发布与数据类任务，模拟「只做主流程」
ir2 = copy.deepcopy(ir)
ir2["tasks"] = [t for t in ir2["tasks"] if t.get("dimension") in ("backend", "frontend")]
path = os.path.join(TESTDIR, "bad_only_main.json")
json.dump(ir2, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
rc, out = run([PY, os.path.join(SCRIPTS, "check_breakdown.py"), "--ir", path, "--source",
               os.path.join(EXAMPLES, "demo_需求原文.txt")])
expect("只做主流程时被判失败", rc == 1, "退出码 %d" % rc)
expect("且提示了缺失的测试/发布维度", "T-DIM-MISS-TEST" in out and "T-DIM-MISS-RELEASE" in out,
       out[-500:])

print("\n[5/5] 源码零外网 / 零第三方依赖扫描")
offenders = []
for fn in sorted(os.listdir(SCRIPTS)):
    if not fn.endswith(".py"):
        continue
    body = open(os.path.join(SCRIPTS, fn), encoding="utf-8").read()
    for m in NET_PAT.finditer(body):
        line = body[:m.start()].count("\n") + 1
        offenders.append("%s:%d %s" % (fn, line, m.group(0)))
    for mod in ("import requests", "import numpy", "import pandas", "from bs4"):
        if mod in body:
            offenders.append("%s 引入第三方 %s" % (fn, mod))
expect("scripts/ 无网络调用与第三方依赖", not offenders, str(offenders))

print("\n" + "=" * 60)
print("通过 %d 项，失败 %d 项" % (oks, len(fails)))
if fails:
    for f in fails:
        print("  FAILED: %s" % f)
    sys.exit(1)
print("全部通过")
sys.exit(0)
