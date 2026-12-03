from gen_capabilities import add_changelog_entry, capability_ids, changelog_entry, render_py, render_ts, shape

CATALOG = {
    "groups": [{"id": "lifecycle"}],
    "capabilities": [
        {"id": "pause", "kind": "boolean", "label": "Pause", "description": "Pause it."},
        {"id": "vcpu", "kind": "number", "unit": "vcpu", "label": "vCPUs", "description": "Cores."},
    ],
}


def test_entry_names_added_and_removed_capabilities_read_from_the_generated_types():
    old = capability_ids(render_ts(CATALOG))
    new = [*old[1:], "gpu"]

    assert old == ["pause", "vcpu"]
    assert changelog_entry(old, new) == "Capability types follow the API catalog: new `gpu`; removed `pause`."
    assert changelog_entry(old, old) == "Capability types follow the API catalog: updated values and descriptions."


def test_entry_goes_first_under_unreleased_whether_or_not_it_has_entries():
    with_entries = "# Changelog\n\n## Unreleased\n\n- older\n\n## 0.1.0\n"
    empty = "# Changelog\n\n## Unreleased\n\n## 0.1.0\n\n- shipped\n"

    assert add_changelog_entry(with_entries, "new") == "# Changelog\n\n## Unreleased\n\n- new\n- older\n\n## 0.1.0\n"
    assert add_changelog_entry(empty, "new") == "# Changelog\n\n## Unreleased\n\n- new\n\n## 0.1.0\n\n- shipped\n"


def reworded(catalog: dict) -> dict:
    caps = [{**c, "description": c["description"] + " Reworded."} for c in catalog["capabilities"]]
    return {**catalog, "capabilities": caps}


def with_enum(values: list[str]) -> dict:
    gpu = {"id": "gpu", "kind": "enum", "values": values, "label": "GPU", "description": "Cards."}
    return {**CATALOG, "capabilities": [*CATALOG["capabilities"], gpu]}


def test_reworded_descriptions_keep_the_shape_and_new_values_change_it():
    for render in (render_ts, render_py):
        assert render(reworded(CATALOG)) != render(CATALOG)
        assert shape(render(reworded(CATALOG))) == shape(render(CATALOG))
        assert shape(render(with_enum(["T4", "L4"]))) != shape(render(with_enum(["T4"])))
        assert shape(render(CATALOG)) != shape(render(with_enum(["T4"])))
