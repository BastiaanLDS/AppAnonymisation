from app.api.project_permissions import ROLE_HIERARCHY, role_allows


def test_project_role_hierarchy() -> None:
    assert role_allows("owner", "admin")
    assert role_allows("admin", "editor")
    assert role_allows("editor", "reviewer")
    assert role_allows("reviewer", "viewer")
    assert not role_allows("viewer", "editor")
    assert not role_allows("unknown", "viewer")


def test_project_roles_are_ordered_and_complete() -> None:
    assert list(ROLE_HIERARCHY) == ["viewer", "reviewer", "editor", "admin", "owner"]
    for lower, higher in zip(ROLE_HIERARCHY, list(ROLE_HIERARCHY)[1:]):
        assert role_allows(higher, lower)
        assert not role_allows(lower, higher)


def test_reviewer_can_review_but_cannot_apply_corrections() -> None:
    assert role_allows("reviewer", "reviewer")
    assert not role_allows("reviewer", "editor")
    assert role_allows("editor", "editor")
    assert role_allows("admin", "editor")
    assert role_allows("owner", "editor")
    assert not role_allows("viewer", "reviewer")
