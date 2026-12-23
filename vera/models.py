from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Workflow(StrEnum):
    LINEAR = "linear"
    ORDER = "order"
    AIRLINE = "airline"


class Mode(StrEnum):
    MANUAL = "manual"
    RANDOM = "random"
    CLEAN = "clean"


class Fault(StrEnum):
    FALSE_ACCEPTANCE = "false_acceptance"
    FALSE_REJECTION = "false_rejection"
    AGENT_ERROR = "agent_error"


class Policy(StrEnum):
    STANDARD = "standard"
    RISK_AWARE = "risk_aware"
    ALWAYS_CHECK = "always_check"
    NO_VERIFIER = "no_verifier"
    ORACLE = "oracle"


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=False)

    workflow: Workflow = Workflow.LINEAR
    length: int = Field(12, ge=2, le=30)
    order_template: int = Field(0, ge=0, le=5)
    mode: Mode = Mode.MANUAL
    fault: Fault = Fault.FALSE_ACCEPTANCE
    fault_step: int = Field(4, ge=1, le=30)
    seed: int = Field(42, ge=0, le=2**32 - 1)
    agent_error_rate: float = Field(0.10, ge=0, le=1)
    false_acceptance_rate: float = Field(0.20, ge=0, le=1)
    false_rejection_rate: float = Field(0.07, ge=0, le=1)
    revision_regression_rate: float = Field(0.45, ge=0, le=1)
    check_error_rate: float = Field(0.0, ge=0, le=1)
    check_budget: int = Field(8, ge=0, le=120)
    risk_threshold: float = Field(0.58, ge=0, le=1)
    max_retries: int = Field(2, ge=0, le=4)

    @model_validator(mode="after")
    def check_fault_position(self):
        if self.mode == Mode.MANUAL and self.fault_step > self.step_count:
            raise ValueError(f"Fault step must be between 1 and {self.step_count}")
        return self

    @property
    def step_count(self) -> int:
        if self.workflow == Workflow.AIRLINE:
            return 7
        return 12 if self.workflow == Workflow.ORDER else self.length


class RunRequest(Scenario):
    policy: Policy = Policy.STANDARD


class ExperimentRequest(Scenario):
    trials: int = Field(200, ge=1, le=1000)
