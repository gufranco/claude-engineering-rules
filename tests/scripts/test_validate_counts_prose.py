from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / ".github" / "scripts" / "validate-counts.py"


@pytest.fixture
def counts_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("validate_counts", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rel(module: ModuleType, tmp_path: Path) -> str:
    return os.path.relpath(tmp_path / "doc.md", module.CLAUDE_DIR)


def scan(module: ModuleType, tmp_path: Path, text: str) -> list[str]:
    doc = tmp_path / "doc.md"
    doc.write_text(text)
    mismatches, _ = module.scan_file(str(doc), {"skills": 42, "hooks": 84})
    return mismatches


def test_line_leading_skills_count_mismatch_is_reported(
    counts_module: ModuleType, tmp_path: Path
) -> None:
    # Arrange
    text = "33 skills in [`skills/`](skills/). Each is a folder.\n"

    # Act
    mismatches = scan(counts_module, tmp_path, text)

    # Assert
    assert mismatches == [
        f"  {_rel(counts_module, tmp_path)}:1: skills count leading a line: found 33, expected 42"
    ]


def test_line_leading_hooks_count_mismatch_is_reported(
    counts_module: ModuleType, tmp_path: Path
) -> None:
    # Arrange
    text = "70 hooks in [`hooks/`](hooks/) wired through settings.\n"

    # Act
    mismatches = scan(counts_module, tmp_path, text)

    # Assert
    assert mismatches == [
        f"  {_rel(counts_module, tmp_path)}:1: hooks count leading a line: found 70, expected 84"
    ]


def test_mid_sentence_hooks_in_mismatch_is_reported(
    counts_module: ModuleType, tmp_path: Path
) -> None:
    # Arrange
    text = "The repository ships 12 hooks in the hooks directory.\n"

    # Act
    mismatches = scan(counts_module, tmp_path, text)

    # Assert
    assert mismatches == [
        f"  {_rel(counts_module, tmp_path)}:1: hooks count in prose: found 12, expected 84"
    ]


def test_line_leading_count_with_adjective_is_checked(
    counts_module: ModuleType, tmp_path: Path
) -> None:
    # Arrange
    text = "80 runtime hooks intercept tool calls before they run.\n"

    # Act
    mismatches = scan(counts_module, tmp_path, text)

    # Assert
    assert mismatches == [
        f"  {_rel(counts_module, tmp_path)}:1: hooks count leading a line: found 80, expected 84"
    ]


def test_matching_counts_report_nothing(
    counts_module: ModuleType, tmp_path: Path
) -> None:
    # Arrange
    text = "42 skills in the folder.\n84 hooks intercept tool calls.\n"

    # Act
    mismatches = scan(counts_module, tmp_path, text)

    # Assert
    assert mismatches == []


def test_incidental_numbers_are_not_counts(
    counts_module: ModuleType, tmp_path: Path
) -> None:
    # Arrange
    text = (
        "Choose 2 to 5 skills the resuming agent should consider.\n"
        "- The Hooks table now lists all 44 hooks, previously 30.\n"
    )

    # Act
    mismatches = scan(counts_module, tmp_path, text)

    # Assert
    assert mismatches == []


FULL_COUNTS = {
    "skills": 42,
    "hooks": 84,
    "rules": 45,
    "lang_rules": 5,
    "standards": 139,
    "agents": 18,
    "mcp_servers": 42,
}


def scan_all(module: ModuleType, tmp_path: Path, text: str) -> list[str]:
    doc = tmp_path / "doc.md"
    doc.write_text(text)
    mismatches, _ = module.scan_file(str(doc), FULL_COUNTS)
    return mismatches


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "83 standards in [`standards/`](standards/). Each entry.\n",
            "standards count leading a line: found 83, expected 139",
        ),
        (
            "44 rules in [`rules/`](rules/) plus 5 in [`rules/lang/`](rules/lang/).\n",
            "rules count leading a line: found 44, expected 45",
        ),
        (
            "45 rules in [`rules/`](rules/) plus 4 in [`rules/lang/`](rules/lang/).\n",
            "language rules count: found 4, expected 5",
        ),
        (
            "Plus 6 language-specific files in [`rules/lang/`](rules/lang/).\n",
            "language files count: found 6, expected 5",
        ),
        (
            "20 specialized subagents in [`agents/`](agents/).\n",
            "agents count in prose: found 20, expected 18",
        ),
        (
            "  agents/                20 specialized subagents\n",
            "agents count in prose: found 20, expected 18",
        ),
        ("**17** custom agents\n", "agents count in bold: found 17, expected 18"),
        (
            "36 MCP servers wired in settings.\n",
            "MCP servers count: found 36, expected 42",
        ),
        (
            "The 76 standards total roughly 16,000 lines.\n",
            "standards total in prose: found 76, expected 139",
        ),
        (
            "  rules/                 44 short rule cores, each linking.\n",
            "rule cores count: found 44, expected 45",
        ),
        (
            "    lang/                4 language-specific cores: TypeScript.\n",
            "language cores count: found 4, expected 5",
        ),
        (
            "  skills/                40 slash-command skills\n",
            "skills count in tree: found 40, expected 42",
        ),
        (
            "  hooks/                 80 runtime hooks\n",
            "hooks count in tree: found 80, expected 84",
        ),
    ],
)
def test_readme_count_prose_mismatch_is_reported(
    counts_module: ModuleType, tmp_path: Path, text: str, expected: str
) -> None:
    # Arrange
    doc = tmp_path / "doc.md"
    doc.write_text(text)

    # Act
    mismatches, _ = counts_module.scan_file(str(doc), FULL_COUNTS)

    # Assert
    assert mismatches == [f"  {_rel(counts_module, tmp_path)}:1: {expected}"]


def test_readme_count_prose_matching_reports_nothing(
    counts_module: ModuleType, tmp_path: Path
) -> None:
    # Arrange
    text = (
        "139 standards in [`standards/`](standards/).\n"
        "45 rules in [`rules/`](rules/) plus 5 in [`rules/lang/`](rules/lang/).\n"
        "Plus 5 language-specific files in [`rules/lang/`](rules/lang/).\n"
        "18 specialized subagents in [`agents/`](agents/).\n"
        "42 MCP servers wired in settings.\n"
        "The 139 standards total roughly 26,000 lines.\n"
    )

    # Act
    mismatches = scan_all(counts_module, tmp_path, text)

    # Assert
    assert mismatches == []


def test_derived_counts_include_agents_and_language_rules(
    counts_module: ModuleType,
) -> None:
    # Arrange
    agents = [
        p
        for p in (REPO_ROOT / "agents").glob("*.md")
        if p.name not in {"TEMPLATE.md", "_shared-principles.md"}
    ]
    lang_rules = [
        p for p in (REPO_ROOT / "rules" / "lang").glob("*.md") if p.name != "README.md"
    ]

    # Act
    counts = counts_module.derive_counts()

    # Assert
    assert counts["agents"] == len(agents)
    assert counts["lang_rules"] == len(lang_rules)


TRANSLATED_COUNTS = {
    "always_on_rules": 52,
    "standards": 154,
    "skills": 43,
    "hooks": 116,
    "agents": 23,
    "mcp_servers": 42,
}


@pytest.mark.parametrize(
    ("line", "label", "found", "expected"),
    [
        ("hooks, and 18 agents, plus", "agents count in the summary", 18, 23),
        ("常時ロードされるルール50件、", "always-on rules count in Japanese", 50, 52),
        ("オンデマンドの標準150件、", "standards count in Japanese", 150, 154),
        ("スキル40件、", "skills count in Japanese", 40, 43),
        ("フック110件、", "hooks count in Japanese", 110, 116),
        ("エージェント18件に加え", "agents count in Japanese", 18, 23),
        (
            "に18件の専門サブエージェントがあります。",
            "agents count in Japanese prose",
            18,
            23,
        ),
        ("50 条常驻规则、", "always-on rules count in Chinese", 50, 52),
        ("50 條常駐規則、", "always-on rules count in Chinese", 50, 52),
        ("150 份按需加载的标准、", "standards count in Chinese", 150, 154),
        ("150 份按需載入的標準、", "standards count in Chinese", 150, 154),
        ("40 个技能、", "skills count in Chinese", 40, 43),
        ("40 個技能、", "skills count in Chinese", 40, 43),
        ("110 个钩子和", "hooks count in Chinese", 110, 116),
        ("110 個鈎子和", "hooks count in Chinese", 110, 116),
        ("和 18 个代理，", "agents count in Chinese", 18, 23),
        ("中有 18 個專門的子代理。", "agents count in Chinese", 18, 23),
        ("に150件の標準があります", "standards count in Japanese prose", 150, 154),
        ("に40件のスキルがあります", "skills count in Japanese prose", 40, 43),
        ("に110件のフックがあり", "hooks count in Japanese prose", 110, 116),
        ("に40件のMCPサーバーが接続", "MCP servers count in Japanese", 40, 42),
        ("中有 150 份标准。", "standards count in Chinese prose", 150, 154),
        ("150 份標準合計", "standards count in Chinese prose", 150, 154),
        ("接入了 40 个 MCP 服务器：", "MCP servers count in Chinese", 40, 42),
        ("接駁了 40 個 MCP 伺服器：", "MCP servers count in Chinese", 40, 42),
    ],
)
def test_a_stale_translated_count_is_reported(
    counts_module: ModuleType,
    tmp_path: Path,
    line: str,
    label: str,
    found: int,
    expected: int,
) -> None:
    # Arrange
    doc = tmp_path / "doc.md"
    doc.write_text(line + "\n", encoding="utf-8")

    # Act
    mismatches, _ = counts_module.scan_file(str(doc), TRANSLATED_COUNTS)

    # Assert
    assert mismatches == [
        f"  {_rel(counts_module, tmp_path)}:1: {label}: found {found}, expected {expected}"
    ]


def test_a_current_translated_count_is_accepted(
    counts_module: ModuleType, tmp_path: Path
) -> None:
    # Arrange
    doc = tmp_path / "doc.md"
    doc.write_text(
        "52 条常驻规则、154 份按需加载的标准、43 个技能、116 个钩子和 23 个代理\n",
        encoding="utf-8",
    )

    # Act
    mismatches, _ = counts_module.scan_file(str(doc), TRANSLATED_COUNTS)

    # Assert
    assert mismatches == []
