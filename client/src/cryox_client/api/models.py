"""Browser request types. The Linux core remains responsible for scientific validation."""

from typing import Annotated, Literal, NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field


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


class Selection(Request):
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


class Generation(Request):
    name: Literal["pyxtal", "tcsp", "mattergen", "crystalflow"]
    mode: Literal["formula", "unconditional", "chemical_system"]
    parameters: dict[str, int | float | bool | None]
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


class Export(Request):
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
    reuse: list[Literal["mattergen", "crystalflow"]] = Field(default_factory=list)
    ap_wheel: Directory = ""
    calculators: dict[Literal["ase", "symmetrix", "torch_sim"], Directory] = Field(default_factory=dict)
    wheelhouse: Directory = "~/cryox/wheels"
    sources: Directory = "~/packages"
    weights: Directory = "~/models"
    adapter: Directory = "~/cryox/cryoxplorer_generators-0.1.0+workbench.2-py3-none-any.whl"
    mattergen: Directory = "~/cryox-envs/mattergen"
    crystalflow: Directory = "~/cryox-envs/crystalflow"


class NodeCheck(Request):
    target: Target | None = None
    confirmed: bool
    slurm: dict[str, str]
    storage: Directory | None = None
