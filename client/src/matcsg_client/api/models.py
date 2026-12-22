"""Browser request types. The Linux core remains responsible for scientific validation."""

from typing import Annotated, Literal, NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field

from matcsg_client import __version__


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


Identifier = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Directory = Annotated[str, Field(max_length=4096)]
ParameterKey = Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]{0,63}$")]


class StorageCheck(Request):
    path: Directory
    new_root: bool = False
    id: Identifier | None = None
    name: str | None = Field(default=None, max_length=150)


class StorageAuthorization(Request):
    path: Directory
    confirmed: bool


class DirectoryPage(Request):
    path: Directory
    after: str = Field(default="", max_length=255)


class NewFolder(Request):
    path: Directory
    name: str = Field(min_length=1, max_length=255)


class ExperimentFile(Request):
    section: Literal["run", "outputs", "management"]
    path: Directory


class ExperimentFiles(ExperimentFile):
    after: str = Field(default="", max_length=255)


class PreferencesRequest(Request):
    auto_connect: bool | None = None
    auto_reconnect: bool | None = None
    environment: str
    language: Literal["zh", "en"]
    theme: Literal["light", "dark"] | None = None
    pinned: dict[ParameterKey, Annotated[list[ParameterKey], Field(max_length=64)]] | None = Field(
        default=None, max_length=64
    )


class Host(Request):
    name: str
    host: str
    port: int | None = Field(default=None, ge=1, le=65535)
    temporary: bool = False


class Discovery(Request):
    attempt: Identifier | None = None
    language: Literal["zh", "en"] | None = None
    theme: Literal["light", "dark"] | None = None


class ConnectionAttempt(Request):
    attempt: Identifier


class Selection(Discovery):
    silent: bool = False
    directory: str | None = Field(default=None, max_length=512)
    direct_agent: bool = False


class RunOptions(TypedDict):
    num_structures: int
    chunk_size: NotRequired[int]
    candidate_timeout: NotRequired[int | float]
    max_running_time: NotRequired[int | float]


class Relaxation(TypedDict, total=False):
    backend: str
    model: str
    optimizer: str
    fmax: float
    max_iterations: int
    pressure_gpa: float
    device: str
    batch_size: int
    keep: bool
    omp_num_threads: int
    mkl_num_threads: int


class Slurm(TypedDict, total=False):
    partition: str
    account: str
    time_limit: str
    memory: str
    gres: str
    cpus_per_task: int


class Defaults(Request):
    execution: Literal["direct", "slurm"]
    slurm: Slurm
    gpu_slurm: Slurm | None = None
    saved_mode: Literal["cpu", "gpu"] | None = None


class WyckoffSite(TypedDict):
    wyckoff: str
    coords: NotRequired[list[float]]


class PairDistance(TypedDict):
    elements: list[str]
    distance: float


GeneratorParameter = (
    int | float | bool | str | dict[str, float] | dict[str, list[WyckoffSite]] | list[PairDistance] | None
)


class Generation(Request):
    name: Literal["pyxtal", "tcsp", "mattergen", "crystalflow"]
    mode: Literal["formula", "unconditional", "chemical_system", "property"]
    model_id: ParameterKey | None = None
    parameters: dict[str, GeneratorParameter]
    tasks: list[dict] | None = Field(default=None, min_length=1, max_length=10000)


class Optimization(Request):
    cpu_budget: int = Field(ge=1, le=65536)
    gpu_budget: int = Field(default=0, ge=0)
    calibration_id: Identifier | None = None


class Settings(TypedDict):
    name: str
    options: RunOptions
    relaxation: Relaxation
    formulas: NotRequired[list[str]]
    profile: NotRequired[str]
    generation: NotRequired[Generation]
    optimization: NotRequired[Optimization]
    check_environment: NotRequired[bool]
    seed: NotRequired[str]
    workers: NotRequired[int]
    replay: NotRequired[Identifier]
    stage: NotRequired[Identifier]
    slurm: NotRequired[Slurm]


class Template(Request):
    name: str
    value: Settings | None


class Experiment(Request):
    environment: str
    id: Identifier
    settings: Settings
    cpu_budget: int | None = Field(default=None, ge=1)
    storage: Directory | None = None


class Calibration(Experiment):
    seconds: int = Field(default=600, ge=1, le=86400)
    reuse: bool = True


class Submission(Experiment):
    preview: str


class ImportRun(Request):
    environment: str
    id: Identifier
    name: str = Field(max_length=150)
    path: str


class Operation(Request):
    request_id: Identifier
    confirmed: bool


class ExperimentBatch(Request):
    environment: str
    ids: list[Identifier] = Field(min_length=1, max_length=10000)


class CandidateLocation(Request):
    task: str = Field(min_length=1, max_length=512)
    attempt: int = Field(ge=1)
    checksum: str = Field(min_length=1, max_length=128)


class ExperimentView(Request):
    """Only local navigation data, never scientific inputs or transient row IDs."""

    tab: Literal["overview", "analysis", "viewer", "usage", "logs", "files"] = "overview"
    task: str = Field(default="", max_length=512)
    composition: str = Field(default="", max_length=1024)
    selection: CandidateLocation | None = None
    search: str = Field(default="", max_length=512)
    task_search: str = Field(default="", max_length=512)
    order: Literal["count", "formula"] = "formula"
    group_page: int = Field(default=0, ge=0)
    view: Literal["ranked", "all", "GENERATED", "CONVERGED", "NONCONVERGED", "INVALID", "GENERATION_FAILED"] = "ranked"
    failure_view: Literal["all", "INVALID", "GENERATION_FAILED"] = "all"
    top_n: int = Field(default=10, ge=0, le=100000)
    window: float | None = Field(default=None, ge=0)
    offset: int = Field(default=0, ge=0)
    table_scroll: int = Field(default=0, ge=0, le=1000000)
    chart: Literal["points", "distribution", "trend", "table"] = "table"
    viewer_repeat: Literal[1, 2, 3, 4] = 1
    viewer_box: bool = True
    viewer_frame: int | None = Field(default=None, ge=0, lt=5000)
    viewer_metric: Literal["energy", "fmax", "volume"] = "energy"
    resource_task: str = Field(default="", max_length=512)
    resource_period: Literal[0, 300, 1800, 3600] | None = None
    log_search: str = Field(default="", max_length=512)
    log_level: str = Field(default="", max_length=40)
    log_date: str = Field(default="", max_length=40)
    log_kind: str = Field(default="events", max_length=40)
    log_part: int = Field(default=0, ge=0)
    file: ExperimentFile | None = None


class PurgeConfirmation(Request):
    request_id: Identifier
    token: str = Field(pattern=r"^[0-9a-f]{64}$")
    name: str = Field(min_length=1, max_length=150)


class Export(Request):
    layout: Literal["flat", "grouped"] = "flat"
    formats: list[Literal["csv", "cell", "res", "cif"]] = Field(min_length=1, max_length=4)
    ids: list[Identifier] = Field(default_factory=list, max_length=10000)
    top_n: int = Field(default=10, ge=1, le=100000)
    window: float | None = Field(default=None, ge=0)
    view: Literal["ranked", "all", "GENERATED"] = "ranked"


class Compare(Request):
    ids: list[Identifier] = Field(min_length=1, max_length=50)
    reference: str | None = None


class Stage(Request):
    ids: list[Identifier] = Field(min_length=1, max_length=1000)


class CsvInput(Request):
    text: str


class Formulas(Request):
    environment: str
    formulas: list[str] = Field(min_length=1, max_length=10000)


class Target(Request):
    generator: str = "airss"
    operation: Literal["generate", "search", "replay"] = "generate"
    mode: str = ""
    backend: str = "symmetrix"
    device: Literal["cpu", "cuda"] = "cpu"
    model: str = ""
    profile: str = ""
    slurm: bool | None = None
    gres: str = ""


class Diagnostics(Request):
    target: Target | None = None
    deep: bool = False
    task_only: bool = False


class ResourceEntry(Request):
    name: str
    kind: Literal["model", "tcsp", "mattergen", "crystalflow"]
    mode: str
    paths: dict[str, Directory]
    model_dirs: dict[str, Directory] | None = Field(default=None, max_length=9)


class GeneratorProject(Request):
    """Read-only paths for a single, user-selected project on the connected host."""

    kind: Literal["mattergen", "crystalflow"]
    source_root: Directory
    environment: Directory | None = None
    model_root: Directory | None = None
    environment_file: Directory | None = None


class RegistrationPreview(Request):
    entry: ResourceEntry


class Registration(RegistrationPreview):
    preview: str
    confirmed: bool


class InstallPlan(Request):
    features: list[
        Literal[
            "core",
            "airss",
            "tcsp",
            "pyxtal",
            "symmetrix",
            "ase",
            "torch_sim",
            "mattergen",
            "crystalflow",
            "slurm",
            "gpu",
        ]
    ]
    core: Directory
    package: Directory
    offline: bool = False
    existing: bool = False
    purpose: Literal["install", "weights", "inventory", "adapter", "source"] = "install"
    projects: dict[Literal["mattergen", "crystalflow"], Directory] = Field(default_factory=dict)
    model_dirs: dict[str, Directory] = Field(default_factory=dict, max_length=13)
    mattergen_models: list[str] | None = None
    crystalflow_models: list[str] | None = None
    mattergen_download: Literal["lfs", "direct"] = "lfs"
    verify_only: bool = False
    reuse: list[Literal["mattergen", "crystalflow"]] = Field(default_factory=list)
    ap_wheel: Directory = ""
    calculators: dict[Literal["ase", "symmetrix", "torch_sim"], Directory] = Field(default_factory=dict)
    wheelhouse: Directory = "~/matcsg/wheels"
    sources: Directory = "~/packages"
    weights: Directory = "~/models"
    model_roots: dict[Literal["mattergen", "crystalflow"], Directory] = Field(default_factory=dict)
    adapter: Directory = f"~/matcsg/matcsg_generators-{__version__}-py3-none-any.whl"
    mattergen: Directory = "~/matcsg-envs/mattergen"
    crystalflow: Directory = "~/matcsg-envs/crystalflow"


class NodeCheck(Request):
    target: Target | None = None
    confirmed: bool
    slurm: dict[str, str]
    storage: Directory | None = None
