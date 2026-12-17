"""Browser request types. The Linux core remains responsible for scientific validation."""

from typing import Annotated, Literal, NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


Identifier = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


class PreferencesRequest(Request):
    environment: str
    language: Literal["zh", "en"]
    theme: Literal["light", "dark"] | None = None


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


class Settings(TypedDict):
    name: str
    options: RunOptions
    relaxation: Relaxation
    formulas: NotRequired[list[str]]
    profile: NotRequired[str]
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


class NodeCheck(Request):
    confirmed: bool
    slurm: dict[str, str]
