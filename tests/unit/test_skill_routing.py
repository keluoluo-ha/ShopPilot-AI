import pytest

from backend.services.skills import catalog, instructions, resource_paths, select_skills


@pytest.mark.parametrize(("query", "names"), [
    ("做选品", ["product-selection"]), ("店铺搭建", ["store-building"]),
    ("是否复测，利润够吗", ["product-testing", "profit-analysis"]),
    ("分镜", ["content-production"]), ("拒收", ["operation-risk"]), ("今天好", []),
])
def test_selection(query, names):
    assert [s.name for s in select_skills(query)] == ["tk-" + name for name in names]


def test_optional_resources():
    for skill in catalog().values():
        assert "references/check.md" not in resource_paths(skill.name, "")
        assert "references/check.md" in resource_paths(skill.name, skill.reference_when)
        assert instructions(skill.name, skill.reference_when)
