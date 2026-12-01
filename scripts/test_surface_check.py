from surface_check import missing

MANIFEST = {
    "request_fields": {
        "create.idle_timeout": {"ts": "idleTimeout", "py": "idle_timeout"},
        "create.devices.model": {"ts": {"na": "dropped"}, "py": {"na": "dropped"}},
    },
    "routes": {"get-key": {"ts": "key", "py": "key"}},
    "response_fields": {"id": {"ts": "id", "py": "id"}},
}


def test_passes_when_both_sdks_have_every_claimed_name():
    ts = "idleTimeout?: number;\nkey(): Promise<KeyInfo> {}\nid: string;"
    py = "idle_timeout: int | None = None,\ndef key(self) -> KeyInfo:\nself.id: str = info['id']"

    assert missing(MANIFEST, ts, py) == []


def test_names_each_missing_field_and_route_and_skips_not_applicable_ones():
    ts = "timeout?: number;\nid: string;"
    py = "def keys(self):\nself.id = 1\nidle_timeout: int"

    assert missing(MANIFEST, ts, py) == [
        "request_fields create.idle_timeout: ts has no `idleTimeout`",
        "routes get-key: ts has no `key`",
        "routes get-key: py has no `key`",
    ]


def test_checks_the_price_types_the_manifest_declares():
    manifest = {"prices": {"templates.price": {"ts": "TemplatePrice", "py": "price"}}}

    assert missing(manifest, "export type TemplatePrice = {", "price: TemplatePrice") == []
    assert missing(manifest, "price?: number;", "prices = []") == [
        "prices templates.price: ts has no `TemplatePrice`",
        "prices templates.price: py has no `price`",
    ]
