"""Check the repository's entry points without installing an agent or a YAML dependency."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def local_links(source):
    for url in re.findall(r"\]\(([^)# ]+)(?:#[^)]*)?\)", source.read_text(encoding="utf8")):
        if "://" not in url:
            target = (source.parent / url).resolve()
            assert target.is_relative_to(ROOT) and target.is_file(), (source, url)
            yield target


def test_financial_workflows_are_reachable_in_a_checkout():
    entry = ROOT / "AGENTS.md"
    links = set(local_links(entry))
    skills = {ROOT / ".agents/skills" / name / "SKILL.md" for name in ("investigate-financial-document", "qualify-financial-change")}
    assert skills <= links
    references = set()
    for path in skills:
        start, header, body = path.read_text(encoding="utf8").split("---\n", 2)
        fields = dict(line.split(": ", 1) for line in header.splitlines())
        assert not start and body.strip()
        assert fields["name"] == path.parent.name and fields["description"].strip()
        references.update(local_links(path))
    assert ROOT / "docs/financial-contracts.md" in references
    assert ROOT / "docs/h3-finance.md" in references
    for reference in references:
        if reference.is_relative_to(ROOT / ".agents"):
            list(local_links(reference))
