from app.api.project_permissions import role_allows


def test_project_role_hierarchy() -> None:
    assert role_allows("owner", "admin")
    assert role_allows("admin", "editor")
    assert role_allows("editor", "reviewer")
    assert role_allows("reviewer", "viewer")
    assert not role_allows("viewer", "editor")
    assert not role_allows("unknown", "viewer")
