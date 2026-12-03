
import pytest

from scripts.audit_road_od_delivery import direction_ok, unique_records


@pytest.mark.parametrize(("code", "forward", "reverse", "expected"), [
    ("B", 90, 90, True), ("F", 90, -1, True), ("T", -1, 90, True),
    ("F", -1, 90, False), ("T", -2, 90, False), ("B", float("nan"), 90, False),
])
def test_direction_weights(code, forward, reverse, expected):
    assert direction_ok(code, forward, reverse) is expected


def test_duplicate_ids_cannot_be_used_as_od_foreign_keys():
    with pytest.raises(ValueError, match="Duplicate or blank"):
        unique_records([{"grid_id": "A"}, {"grid_id": "A"}], "grid_id")
