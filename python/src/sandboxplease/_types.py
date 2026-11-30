from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, TypedDict, Union

from ._capabilities import CapabilityRequirements, RequireName

Feature = Literal["pause", "ports", "fork", "snapshot", "custom_image", "mobile_devices", "internet", "registries"]
"""``fork`` copies a sandbox with its memory and running processes, ``snapshot`` with its filesystem only.
``internet`` and ``registries`` are measured daily: open internet, or at least PyPI and npm."""
DeviceKind = Literal[
    "android_phone",
    "android_tablet",
    "ios_simulator",
    "ipad",
    "apple_watch",
    "iphone_duo",
    "android_physical",
    "android_tv",
    "iphone_physical",
]
Region = Literal["eu", "us"]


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


class NetworkAllow(TypedDict):
    """Only these domains (``*.`` wildcards), IPs and CIDR ranges; private and metadata addresses stay blocked."""

    allow: list[str]


NetworkPolicy = Union[Literal["allow-all", "deny-all"], NetworkAllow]  # noqa: UP007


class GpuRequest(TypedDict, total=False):
    """GPUs to attach: ``type`` a model (``"T4"``, ``"A100"``, ``"H100"``…) or ``"any"``, ``count`` 1 to 8,
    ``min_vram_gb`` the least memory per GPU."""

    type: str
    count: int
    min_vram_gb: float


class Gpu(TypedDict):
    type: str
    count: int
    vram_gb: float


class _DeviceRequired(TypedDict):
    kind: DeviceKind


class DeviceRequest(_DeviceRequired, total=False):
    """A cloud mobile device to attach. ``os_version`` is a major version (``"15"``, ``"27"``), latest when left out.
    ``android_physical``, ``android_tv`` and ``iphone_physical`` are coming soon and raise ``FeatureNotLiveError``."""

    os_version: str


class Device(_DeviceRequired, total=False):
    """An attached device; ``id`` names it to miniSandbox's device tool inside the sandbox. A paused sandbox lists its
    devices without ``id``: the pause released them and resume boots new ones of the same kinds."""

    id: str
    model: str
    os_version: str


class E2BOptions(TypedDict, total=False):
    """E2B ``POST /v2/sandboxes`` fields (also miniSandbox)."""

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


FallbackReason = Literal[
    "network_policy_unsupported",
    "no_internet",
    "unsupported_feature",
    "region",
    "size",
    "base_image_unavailable",
    "no_credentials",
    "unpriced",
    "byok_only",
    "low_funds",
    "unhealthy",
    "key_policy",
    "private_template",
    "insufficient_balance",
    "ignored",
    "plan_limit",
    "rate_limited",
    "auth_refused",
    "no_capacity",
    "timeout",
    "unreachable",
    "provider_error",
    "adapter_error",
    "unavailable",
]


Fallback = TypedDict("Fallback", {"from": str, "reason": FallbackReason, "message": str})
"""The provider the router tried first (``from``), why it moved on (``reason``) and what happened, in a sentence."""


class SandboxSize(TypedDict):
    name: str
    cpu: float
    memory_gb: float


class CustomSize(TypedDict):
    cpu: float
    memory_gb: float


class TemplateSize(TypedDict):
    cpu: float
    memory_gb: float


class Template(TypedDict):
    """A template a provider starts sandboxes from: pass ``name`` as ``template`` to ``sandboxes.create()``.

    ``source`` is ``"sandboxplease"`` (sandboxplease/base), ``"public"`` (the provider's own) or ``"yours"`` (built by
    your provider account). ``size`` is ``None`` when it runs at the size you ask for. ``usable_on`` holds
    ``"credits"`` and/or ``"byok"`` (your own provider key).
    """

    name: str
    provider: str
    source: Literal["sandboxplease", "public", "yours"]
    size: TemplateSize | None
    tools: list[str]
    usable_on: list[Literal["credits", "byok"]]
    updated_at: str | None


class ProviderTemplates(TypedDict):
    """``any_image``: any public container image runs there too. ``yours`` is ``"no_key"`` until you add your key."""

    id: str
    any_image: bool
    yours: Literal["listed", "no_key", "unsupported", "unavailable"]


class TemplateList(TypedDict):
    data: list[Template]
    providers: list[ProviderTemplates]


class Snapshot(TypedDict):
    """A copy of a sandbox to start new sandboxes from, kept 7 days unless deleted sooner.

    ``kind`` is ``"fork"`` when the provider keeps memory and running processes, ``"snapshot"`` for the filesystem
    only. ``storage_cost`` is the USD billed for its storage, charged once when it is deleted or expires.
    """

    id: str
    sandbox_id: str
    provider: str
    kind: Literal["fork", "snapshot"]
    region: Region | None
    size: SandboxSize
    size_bytes: int | None
    billing: Literal["credits", "byok"]
    storage_cost: float
    status: Literal["ready", "expired", "deleted"]
    created_at: str
    expires_at: str
    deleted_at: str | None


@dataclass(frozen=True)
class ExecResult:
    """Output of a finished command. A non-zero ``exit_code`` is returned, not raised, unless ``check=True``."""

    stdout: str
    stderr: str
    exit_code: int


class FileEntry(TypedDict):
    name: str
    path: str
    type: Literal["file", "dir"]


class CatalogDevice(TypedDict):
    """A device kind in the catalog. ``price_per_minute`` is USD per started minute while attached, billed on
    credits even on your own provider key; ``None`` until the kind is priced."""

    kind: DeviceKind
    label: str
    os: str
    availability: Literal["available", "coming_soon"]
    price_per_minute: float | None


class KillAllResult(TypedDict):
    """``pending`` sandboxes are still stopping on their provider: no longer billed, retried every minute."""

    killed: int
    pending: int
    killed_ids: list[str]
    pending_ids: list[str]


class QuoteSize(TypedDict):
    name: str
    cpu: float
    memory_gb: float


class QuoteGpu(TypedDict):
    type: str
    count: int
    vram_gb: float


class QuotePrice(TypedDict):
    """USD per hour; ``total`` is the rate the sandbox bills while it runs."""

    compute: float
    gpu: float
    devices: float
    total: float


class QuoteBilledPer(TypedDict):
    """``boot`` is ``False`` when the provider does not bill the time the sandbox takes to start."""

    increment_s: int
    minimum_s: int
    boot: bool


class QuoteEstimate(TypedDict):
    duration_s: int
    cost: float


class QuoteCandidate(TypedDict):
    """A provider ``sandboxes.create()`` with the same arguments would try. ``size`` is what it really serves;
    ``estimate`` is ``None`` without ``duration``."""

    provider: str
    name: str
    sandbox: str
    billing: Literal["credits", "byok"]
    region: Region | None
    size: QuoteSize
    gpu: QuoteGpu | None
    price_per_hour: QuotePrice
    billed_per: QuoteBilledPer
    estimate: QuoteEstimate | None
    unmetered_charges: list[str]
    cold_start_p50_ms: int | None
    lifetime_s: int
    """Seconds the sandbox would live: ``timeout``, shortened by your key's lifetime rules."""


class QuoteLimit(TypedDict):
    """A limit of your account, workspace or key; ``refuses`` when a create with the same arguments fails
    with ``code``, otherwise it shortens the sandbox. ``lift`` says how to lift it."""

    limit: str
    refuses: bool
    code: str | None
    message: str
    lift: str


QuoteUnlock = Literal["own_key", "enablement", "credits_paused", "unhealthy", "balance", "key_policy"]


class QuoteSkip(TypedDict):
    """A provider left out, with the reason in a sentence; ``unlock`` says what makes it usable, ``None`` when
    it cannot run the request at all."""

    provider: str
    name: str
    reason: str
    message: str
    unlock: QuoteUnlock | None


class Quote(TypedDict):
    """``candidates`` are in the order ``sandboxes.create()`` would try them: the first is the one it picks."""

    view: Literal["public", "account"]
    limits: list[QuoteLimit]
    candidates: list[QuoteCandidate]
    skipped: list[QuoteSkip]


class KeyInfo(TypedDict):
    """``credit_limit_usd`` and ``limit_remaining_usd`` are ``None`` when the key has no credit limit."""

    name: str
    balance_usd: float
    credit_limit_usd: float | None
    limit_remaining_usd: float | None
    usage_usd: float
    limit_reset: str | None


class BaseImageProvider(TypedDict):
    """``via`` is ``"template"`` when the provider stores the image, ``"bootstrap"`` when it is installed at create;
    ``bootstrap_s`` is what a bootstrap adds to the cold start."""

    id: str
    name: str
    via: str
    available: bool
    bootstrap_s: float | None
    verified_at: str | None
    verify_output: str | None


class BaseImage(TypedDict):
    """``sandboxplease/base`` on every provider: how it gets there, whether it runs there now, and its last verify."""

    image: str
    version: str
    expected_verify_output: str
    providers: list[BaseImageProvider]


SandboxInfo = dict[str, Any]
Catalog = dict[str, Any]
