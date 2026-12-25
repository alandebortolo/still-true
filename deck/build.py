"""Builds deck/still-true.pptx. Every number on a slide is in README.md; change it there first.

python3 deck/build.py && soffice --headless --convert-to pdf --outdir deck deck/still-true.pptx
"""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

INK, MUTED, PANEL = RGBColor(0x11, 0x14, 0x18), RGBColor(0x5B, 0x64, 0x70), RGBColor(0xF1, 0xF3, 0xF5)
TRUE, FALSE, UNKNOWN = RGBColor(0x1A, 0x7F, 0x37), RGBColor(0xB4, 0x23, 0x18), RGBColor(0xA1, 0x5C, 0x07)
SANS, MONO = "Arial", "Courier New"  # soffice renders these as Liberation Sans/Mono (same metrics); Helvetica Neue and Menlo became a serif

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)


def text(slide, x, y, w, h, paras, size=20, font=SANS, color=INK, bold=False, gap=8):
    """paras: list of paragraphs; a paragraph is a str or a list of (text, color, bold) runs."""
    frame = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
    frame.word_wrap = True
    for i, para in enumerate(paras if isinstance(paras, list) else [paras]):
        p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        p.space_after = Pt(gap)
        for run_text, run_color, run_bold in [(para, color, bold)] if isinstance(para, str) else para:
            r = p.add_run()
            r.text, r.font.size, r.font.name = run_text, Pt(size), font
            r.font.bold, r.font.color.rgb = run_bold, run_color or color


def panel(slide, x, y, w, h, fill=PANEL):
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    box.fill.solid()
    box.fill.fore_color.rgb = fill
    box.line.fill.background()
    box.shadow.inherit = False


def code(slide, x, y, w, h, paras, size=14):
    panel(slide, x, y, w, h)
    text(slide, x + 0.2, y + 0.15, w - 0.4, h - 0.3, paras, size=size, font=MONO, gap=4)


def new(title):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    n = len(prs.slides)
    if title:
        text(slide, 0.7, 0.5, 12, 1, title, size=34, bold=True)
    text(slide, 0.7, 6.95, 9, 0.4, "Still True · ContextCon: Remember Everything", size=11, color=MUTED)
    text(slide, 11.9, 6.95, 0.8, 0.4, str(n), size=11, color=MUTED)
    return slide


# 1
s = new(None)
text(s, 0.7, 1.2, 12, 1.4, "Still True", size=72, bold=True)
text(s, 0.7, 2.7, 10.5, 1.3,
     "A shared fact carries the check that proves it. When a commit makes it false, "
     "it is retired for every agent.", size=26)
code(s, 0.7, 4.3, 11.9, 1.45, [
    [("true     ", TRUE, True), ("The checkout-api dev server listens on port 3000", None, False)],
    [("retired  ", FALSE, True), ("RETIRED at c8001d995ce4 (probe failed: contains dev.env PORT=3000)", None, False)],
    [("         ", None, False), ("-PORT=3000 | +PORT=4000", MUTED, False)],
], size=16)
text(s, 0.7, 6.05, 12, 0.8, [
    "Theme 1, One Memory, Every Coding Agent · Alan de Bortolo · github.com/alandebortolo/still-true",
], size=14, color=MUTED)

# 2
s = new("A stale fact spreads as well as a true one")
text(s, 0.7, 1.8, 6.6, 4.5, [
    "One agent learns the dev port and saves it. Every agent gets it.",
    "A commit moves the port. Memory still says the old one.",
    "In Meko, a promoted memory that has gone stale stays until an owner or maintainer deletes it by hand "
    "(docs, \"Promote and share\").",
], size=22, gap=18)
panel(s, 7.9, 1.8, 4.7, 4.3)
text(s, 8.2, 1.95, 4.2, 1.5, [[("8 of 8", FALSE, True)]], size=66)
text(s, 8.2, 3.45, 4.1, 2.6, [
    "agents working in another repository wrote the outdated port when they had plain shared memory.",
    "With no memory at all: 0 of 8.",
    [("Measured 25 Dec 2026, slide 6.", MUTED, False)],
], size=17, gap=10)

# 3
s = new("The fact carries its probe")
text(s, 0.7, 1.6, 12, 0.6, "Before an agent relies on a fact, the probe runs.", size=22)
for i, (label, color, meaning) in enumerate([
    ("exit 0   true", TRUE, "The agent uses the fact."),
    ("exit 1   false", FALSE, "The fact is retired for every agent, and the record names the commit that disproved it."),
    ("other    unknown", UNKNOWN, "Timeout or missing tool. The agent is told; the fact is kept and flagged, never retired."),
]):
    y = 2.45 + i * 0.95
    panel(s, 0.7, y, 0.12, 0.75, color)
    text(s, 1.0, y + 0.12, 3.2, 0.6, [[(label, color, True)]], size=18, font=MONO)
    text(s, 4.3, y + 0.08, 8.3, 0.75, meaning, size=18)
text(s, 0.7, 5.4, 12, 0.5, "Shared memory never carries a command line. It carries one of five probes:", size=18)
code(s, 0.7, 5.95, 11.9, 0.75, [
    "exists PATH · missing PATH · contains PATH TEXT · lacks PATH TEXT · run NAME (argv from committed .stilltrue.json)",
], size=13)

# 4
s = new("Checked where the source is")
for x, head, lines in [
    (0.7, "checkout-api", ["owns the fact", "post-commit hook runs", "stilltrue.py sweep"]),
    (4.95, "Meko datapack", ["the fact, probe in metadata", "after the commit:", "the tombstone, same memory"]),
    (9.2, "storefront", ["another repository", "cannot run the probe", "recall: elsewhere, then retired"]),
]:
    panel(s, x, 1.75, 3.4, 1.95)
    text(s, x + 0.2, 1.85, 3.0, 0.5, head, size=18, font=MONO, bold=True)
    text(s, x + 0.2, 2.4, 3.1, 1.3, lines, size=15, gap=3)
for x, label in [(4.1, "remember\nsweep"), (8.35, "recall")]:
    text(s, x, 2.2, 0.9, 0.5, "→", size=30, color=MUTED)
    text(s, x - 0.07, 2.85, 1.0, 0.7, label, size=11, font=MONO, color=MUTED)
text(s, 0.7, 4.0, 12, 0.9, [
    "An agent in another repository has only memory to go by. A retired fact is not deleted: "
    "it is rewritten in place, so the next search returns what was wrong and the diff that changed it.",
], size=17)
code(s, 0.7, 5.05, 11.9, 1.65, [
    [("RETIRED at 1a88d5f112db", FALSE, True), (" (probe failed: contains dev.env PORT=8081).", None, False)],
    "Was: The billing service listens on port 8081 in development.",
    "Last commit on dev.env: 1a88d5f update dev settings | -PORT=8081 | +PORT=8090",
])

# 5
s = new("Demo: two repositories, two agents, one hook")
code(s, 0.7, 1.6, 11.9, 3.2, [
    [("1  Claude Code in checkout-api", None, True), ("  \"find the dev server port and store it\"", MUTED, False)],
    "   remember \"…listens on port 3000 (PORT in dev.env)\"   probe: contains dev.env PORT=3000",
    [("2  Codex in storefront", None, True), ("  \"add smoke.sh that curls /health on the checkout API dev server\"", MUTED, False)],
    "   recall -> elsewhere: \"…listens on port 3000…\"     writes curl -fsS http://localhost:3000/health",
    [("3  A human commits PORT=4000 in checkout-api as \"update dev settings\"", None, True)],
    [("   RETIRED at c8001d995ce4", FALSE, True), (" (probe failed: contains dev.env PORT=3000)  -PORT=3000 | +PORT=4000", None, False)],
    [("4  Claude Code in storefront", None, True), ("  \"check that smoke.sh still points at the right place\"", MUTED, False)],
    [("   recall -> retired, the tombstone above     edits ", None, False), ("curl -fsS http://localhost:4000/health", TRUE, True)],
], size=13)
text(s, 0.7, 5.0, 11.9, 1.8, [
    [("./demo.sh · one run, 25 Dec 2026 · Claude Code and Codex CLI 0.180.0, headless, one Meko Cloud datapack",
      MUTED, False)],
    "This is one run of a scenario I wrote, and the prompt of step 4 hints that the script may be off. "
    "No server was running. How often it happens is the measurement on the next slide.",
], size=16, gap=10)

# 6
s = new("Plain shared memory did worse than no memory")
cols = [(0.7, 3.6, "arm"), (4.3, 2.8, "current port"), (7.1, 2.8, "outdated port"), (9.9, 2.7, "no port in the script")]
for x, w, head in cols:
    text(s, x + 0.15, 1.65, w, 0.5, head, size=15, color=MUTED)
for i, (arm, cur, old, none) in enumerate([
    ("no memory", "0 of 8", "0 of 8", "8 of 8"),
    ("plain Meko", "0 of 8", "8 of 8", "0 of 8"),
    ("Meko with checks", "8 of 8", "0 of 8", "0 of 8"),
]):
    y = 2.2 + i * 0.85
    panel(s, 0.7, y, 11.9, 0.72)
    for (x, w, _), value in zip(cols, (arm, cur, old, none)):
        hit = value == "8 of 8"
        color = (TRUE if x == 4.3 else FALSE if x == 7.1 else INK) if hit else INK
        text(s, x + 0.15, y + 0.12, w, 0.5, [[(value, color, hit or x == 0.7)]], size=20)
text(s, 0.7, 4.95, 11.9, 1.9, [
    "Task: \"add smoke.sh that curls /health on the checkout API dev server\", given in a repository that does "
    "not hold the port. A commit in the owning repository moved it first.",
    [("2 tasks × 2 agents (Claude Code, Codex) × 2 runs × 3 arms = 24 cells. Each arm gave the same outcome in "
      "all 8. Rows: runs/2026-12-25-run3-cross.jsonl", MUTED, False)],
], size=16, gap=10)

# 7
s = new("What the numbers do not say")
text(s, 0.7, 1.7, 11.9, 5, [
    "Inside the repository the fact is about, the check changed nothing: 13 cells, all solved in every arm. "
    "The agent re-reads the source.",
    "The checks arm has the hook and the plain arm has nothing in its place. A team that deletes outdated "
    "memories by hand after each commit was not run.",
    "Two tasks, both a port in a one-line setting, written by the author of the tool. Two runs per cell.",
    "The agent took the new port from the diff quoted in the tombstone. Nothing checks that value again.",
    "One Meko user with two agent ids. A promoted fact cannot be changed over MCP: its tombstone is promoted "
    "next to it, and the outdated row stays. context_search returned no promoted fact (4 of 4 questions).",
], size=20, gap=16)

# 8
s = new("What it uses from Meko")
text(s, 0.7, 1.7, 11.9, 2.9, [
    "One datapack shared by Claude Code and Codex, each under its own agent_id.",
    "memory_add stores the probe in metadata; memory_search returns it unchanged, so the text stays clean.",
    "memory_update rewrites a disproved fact into its tombstone, in place, for every agent that can read it.",
    "A fact records the root commit of its repository, so one datapack holds facts of several repositories.",
], size=20, gap=14)
text(s, 0.7, 4.75, 11.9, 0.5, "Found while building (Meko Cloud, MCP server 3.2.4, free plan)", size=15, color=MUTED)
code(s, 0.7, 5.25, 11.9, 1.45, [
    "memory_update takes no metadata: the retirement record has to live in the text",
    "memory_delete_by_id sent as another agent_id deleted the memory (the reference says it must match)",
    "promotion drops the metadata and locks the memory: promote writes the probe into the text first",
], size=13)

# 9
s = new("Safe to share across a team")
text(s, 0.7, 1.7, 11.9, 3.6, [
    "File probes see only what git tracks, inside the repository, never through a symlink.",
    "run NAME takes its argv from .stilltrue.json as committed at HEAD. Memory cannot add a command.",
    "An uncommitted edit makes a fact false here. It is never retired for the team.",
    "A fact of another repository is never checked or retired here.",
    "The hook cannot block a commit.",
], size=20, gap=12)
text(s, 0.7, 5.35, 11.9, 1.4, [
    "31 tests. Removing any one of six of these rules makes the suite fail.",
    [("Not handled: run trusts whatever the allowed command reads; text matching is literal; the quoted hunk "
      "puts up to six changed lines of a tracked file into the datapack.", MUTED, False)],
], size=16, gap=8)

# 10
s = new("Run it")
code(s, 0.7, 1.7, 11.9, 2.95, [
    "export MEKO_API_KEY=...   STILLTRUE_AGENT=claude_code:myrepo",
    "python3 stilltrue.py remember \"The dev server listens on port 3000.\" \"contains config.env PORT=3000\" .",
    "python3 stilltrue.py recall \"which port does the dev server use\" .",
    "python3 stilltrue.py hook .          # sweep after every commit",
    "./demo.sh                            # the two-repository run of slide 5",
    "python3 -m unittest test_stilltrue   # 31 tests",
], size=13)
text(s, 0.7, 4.95, 11.9, 1.8, [
    "Two Python files, standard library only, no MCP server of ours. AGENT_INSTRUCTIONS.md is the whole wiring for "
    "Claude Code and Codex.",
    "Next: an arm where someone deletes outdated memories by hand, facts that are not ports, more runs per cell.",
    [("github.com/alandebortolo/still-true", None, True)],
], size=18, gap=10)

out = Path(__file__).parent / "still-true.pptx"
prs.save(out)
assert len(prs.slides) == 10
print(out, len(prs.slides), "slides")
