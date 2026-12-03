from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from typing_extensions import NotRequired

from ._capabilities import CapabilityRequirements, RequireName
from ._wire import (
    DeviceKind,
    Region,
)

Feature = Literal["pause", "ports", "fork", "snapshot", "custom_image", "mobile_devices", "internet", "registries"]
"""``fork`` copies a sandbox with its memory and running processes, ``snapshot`` with its filesystem only.
``internet`` and ``registries`` are measured daily: open internet, or at least PyPI and npm."""


DeviceKey = Literal["back", "home", "enter"]
"""A key ``sandbox.devices.key()`` presses. ``"back"`` exists on Android only."""


class ProviderPreferences(TypedDict, total=False):
    """How the router picks and falls back between providers.

    ``order`` is tried first, ``only`` and ``ignore`` filter, ``require`` keeps providers
    with every capability (names, or values and minimums like ``{"gpu": "H100", "vcpu": 8}``),
    ``region`` keeps providers running in ``"eu"`` or ``"us"``, ``sort`` ranks the rest and
    ``allow_fallbacks`` (default True) moves on to the next provider when one fails.
    """

    order: list[str]
    only: list[str]
    ignore: list[str]
    require: list[RequireName] | CapabilityRequirements
    sort: Literal["price", "latency"]
    region: Region
    allow_fallbacks: bool


class GpuRequest(TypedDict, total=False):
    """GPUs to attach: ``type`` a model (``"T4"``, ``"A100"``, ``"H100"``…) or ``"any"``, ``count`` 1 to 8,
    ``min_vram_gb`` the least memory per GPU."""

    type: str
    count: int
    min_vram_gb: float


class _DeviceRequired(TypedDict):
    kind: DeviceKind


class DeviceRequest(_DeviceRequired, total=False):
    """A cloud mobile device to attach. ``os_version`` is a major version (``"15"``, ``"27"``), latest when left out.
    ``android_physical``, ``android_tv`` and ``iphone_physical`` are coming soon and raise ``FeatureNotLiveError``."""

    os_version: str


class E2BOptions(TypedDict, total=False):
    """E2B ``POST /v2/sandboxes`` fields (also onshore.sh)."""

    template: str
    autoPause: bool
    metadata: dict[str, str]
    envVars: dict[str, str]
    network: dict[str, Any]
    volumeMounts: list[dict[str, str]]


class DaytonaOptions(TypedDict, total=False):
    """Daytona ``POST /sandboxes`` fields. ``disk_mib`` needs your own Daytona key."""

    template: str
    labels: dict[str, str]
    region_id: str
    disk_mib: int
    network_policy: dict[str, Any]
    lifecycle_policy: dict[str, Any]
    volumes: list[dict[str, Any]]


class ModalOptions(TypedDict, total=False):
    """Modal ``SandboxCreateParams`` (JS names). ``volumes`` maps a mount path to a Volume name; GPUs go in ``gpu``."""

    template: str
    volumes: dict[str, str]
    regions: list[str]
    workdir: str
    blockNetwork: bool
    encryptedPorts: list[int]


class VercelOptions(TypedDict, total=False):
    """Vercel ``POST /v3/sandboxes`` fields."""

    template: str
    source: dict[str, Any]
    ports: list[int]
    region: str
    networkPolicy: dict[str, Any]


class BlaxelOptions(TypedDict, total=False):
    template: str
    metadata: dict[str, Any]
    spec: dict[str, Any]


class SpritesOptions(TypedDict, total=False):
    url_settings: dict[str, str]


class NorthflankOptions(TypedDict, total=False):
    template: str
    description: str
    tags: list[str]
    ports: list[dict[str, Any]]
    deployment: dict[str, Any]


class CodeSandboxOptions(TypedDict, total=False):
    """Fork request fields; ``start`` goes to the VM start request."""

    template: str
    description: str
    start: dict[str, Any]


class ProviderOptions(TypedDict, total=False):
    """Native create fields per provider, named as in each vendor's API.

    Only the picked provider's entry is sent, so one request can carry options for every fallback.
    ``template`` overrides the generic one for that provider. Fields SandboxPlease sets itself (size,
    timeout, credentials) are refused. Every vendor's fields: https://sandboxplease.com/docs/provider-options
    """

    e2b: E2BOptions
    daytona: DaytonaOptions
    modal: ModalOptions
    vercel: VercelOptions
    blaxel: BlaxelOptions
    sprites: SpritesOptions
    northflank: NorthflankOptions
    codesandbox: CodeSandboxOptions
    minisandbox: E2BOptions


class VercelExecOptions(TypedDict, total=False):
    sudo: bool


class ExecProviderOptions(TypedDict, total=False):
    """Native command fields for the sandbox's provider. Only Vercel takes any today."""

    vercel: VercelExecOptions


AnyProviderOptions = ProviderOptions | dict[str, dict[str, Any]]
AnyExecOptions = ExecProviderOptions | dict[str, dict[str, Any]]


LiveViewKind = Literal["desktop", "browser", "device"]


class LiveViewDevice(TypedDict):
    id: str
    kind: DeviceKind


class LiveViewLink(TypedDict):
    """What ``sandbox.live_view()`` returns: the link to give a person."""

    url: str
    """The page to give a person: it shows the live view."""
    kind: LiveViewKind
    view_only: bool
    expires_at: str
    """When the link stops opening new sessions, an ISO 8601 date."""
    device: NotRequired[LiveViewDevice]
    """The device the link shows, when ``kind`` is ``"device"``."""


class CustomSize(TypedDict):
    cpu: float
    memory_gb: float


@dataclass(frozen=True)
class ExecResult:
    """Output of a finished command. A non-zero ``exit_code`` is returned, not raised, unless ``check=True``."""

    stdout: str
    stderr: str
    exit_code: int


BuildPlatform = Literal["android", "ios"]

BuildStatus = Literal["starting", "syncing", "running", "succeeded", "failed", "cancelled", "timed_out", "lost"]
"""``starting`` waits for the builder, ``syncing`` sends the source to it. Ended: ``succeeded``, ``failed``,
``cancelled``, ``timed_out`` and ``lost``."""


class BuildError(TypedDict):
    """A compiler error the build reported."""

    file: str
    line: int | None
    col: int | None
    message: str


class Build(TypedDict):
    """An app build in a sandbox. Unknown fields are ``None``.

    ``installed_on`` is the id of the device the app was installed on. ``errors`` and ``log_tail`` come once the
    build ended; ``excluded``, only on create, lists the secret-like files not sent to the builder.
    """

    id: str
    sandbox_id: str
    platform: BuildPlatform
    status: BuildStatus
    created_at: str
    started_at: str | None
    ended_at: str | None
    duration_s: float | None
    incremental: bool | None
    exit_code: int | None
    installed_on: str | None
    install_error: str | None
    cancel_reason: str | None
    error: str | None
    errors: NotRequired[list[BuildError]]
    log_tail: NotRequired[str]
    excluded: NotRequired[list[str]]


class BuilderPrice(TypedDict):
    """USD per started minute: ``building`` in a minute where a build ran, ``idle`` otherwise."""

    building: float
    idle: float


class Builder(TypedDict):
    """The cloud machine that builds one platform's apps for a sandbox, created by its first build."""

    id: str
    platform: BuildPlatform
    status: Literal["starting", "ready", "released"]
    created_at: str
    released_at: str | None
    price_per_minute: BuilderPrice
    cost: float
    """USD billed so far."""


class BuildList(TypedDict):
    """The sandbox's builds, newest first, and its builders (released ones stay listed)."""

    builds: list[Build]
    builders: list[Builder]


class AndroidBuildOptions(TypedDict, total=False):
    """``task`` is the Gradle task, ``"assembleDebug"`` by default."""

    task: str
    module: str


class IosBuildOptions(TypedDict, total=False):
    """iOS builds run for the simulator only. ``configuration`` is ``"Debug"`` by default."""

    scheme: str
    workspace: str
    project: str
    configuration: str
    expo_app_dir: str
