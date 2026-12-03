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


def test_a_dotted_route_is_a_method_of_its_namespace_class():
    manifest = {"routes": {"create-build": {"ts": "builds.create", "py": "builds.create"}}}
    ts = "export class Builds {\n  create(options: BuildCreateOptions): Promise<Build> {}\n}\nexport class Sandbox {}"
    py = (
        "class Builds:\n    def get(self, build_id):\n        pass\n\n"
        "class AsyncBuilds:\n    async def create(self, **kw):\n        pass"
    )

    assert missing(manifest, ts, py) == []


def test_a_dotted_route_needs_the_method_inside_its_class():
    manifest = {"routes": {"create-build": {"ts": "builds.create", "py": "builds.create"}}}
    ts = "export class Builds {\n  get(id: string) {}\n}\nexport class Sandboxes {\n  create(p) {}\n}"
    py = (
        "class Builds:\n    def get(self, build_id):\n        pass\n\n"
        "class Sandboxes:\n    def create(self):\n        pass"
    )

    assert missing(manifest, ts, py) == [
        "routes create-build: ts has no `builds.create`",
        "routes create-build: py has no `builds.create`",
    ]


def test_kinds_limits_the_check():
    manifest = {"routes": {"get-key": {"ts": "key", "py": "key"}}, "response_fields": {"x": {"ts": "x", "py": "x"}}}

    assert missing(manifest, "", "", ("routes",)) == [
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
