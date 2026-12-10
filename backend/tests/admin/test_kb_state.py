"""SPEC-W-015 §5.1 · La máquina de estados del documento y el estado de la sincronización."""

import pytest

from cuadre.admin.kb_state import available_actions, can, status_after, sync_status
from cuadre.admin.limits import KB_STATUSES

ACTIONS = ("save", "discard", "publish", "retire", "new_version")

ALLOWED = {
    ("save", "draft"),
    ("discard", "draft"),
    ("publish", "draft"),
    ("retire", "published"),
    ("new_version", "published"),
    ("new_version", "retired"),
}


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("status", KB_STATUSES)
def test_each_action_is_allowed_only_from_its_states(action: str, status: str) -> None:
    assert can(action, status) is ((action, status) in ALLOWED)


def test_unknown_actions_and_states_are_never_allowed() -> None:
    assert not can("borrar", "draft")
    assert not can("save", "archived")
    assert not can("", "")
    assert available_actions("archived") == ()


@pytest.mark.parametrize(
    ("action", "status", "expected"),
    [
        ("save", "draft", "draft"),
        ("discard", "draft", None),
        ("publish", "draft", "published"),
        ("retire", "published", "retired"),
        ("new_version", "published", "published"),
        ("new_version", "retired", "retired"),
    ],
)
def test_the_state_after_each_action(action: str, status: str, expected: str | None) -> None:
    assert status_after(action, status) == expected


@pytest.mark.parametrize(("action", "status"), [(a, s) for a in ACTIONS for s in KB_STATUSES if (a, s) not in ALLOWED])
def test_an_impossible_transition_is_a_programming_error(action: str, status: str) -> None:
    with pytest.raises(ValueError):
        status_after(action, status)


def test_the_actions_of_each_state_in_the_order_of_the_buttons() -> None:
    assert available_actions("draft") == ("save", "publish", "discard")
    assert available_actions("published") == ("retire", "new_version")
    assert available_actions("retired") == ("new_version",)


@pytest.mark.parametrize(
    ("revision", "synced", "expected"),
    [(0, 0, "synced"), (7, 7, "synced"), (7, 6, "pending"), (8, 0, "pending"), (7, 9, "synced")],
)
def test_the_sync_status_is_pending_until_the_agent_has_the_last_revision(
    revision: int, synced: int, expected: str
) -> None:
    assert sync_status(revision, synced) == expected
