from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DataMode = Literal["real_validated", "synthetic_demo"]
ScenarioTime = Literal["14:00", "21:00"]


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: DataMode = "real_validated"
    time: ScenarioTime = "21:00"
    day_type: Literal["weekday"] = "weekday"
    service: str = "outpatient_pediatrics"
    threshold_m: float = Field(default=3000, gt=0, allow_inf_nan=False)

    @field_validator("service")
    @classmethod
    def only_supported_service(cls, value: str) -> str:
        if value != "outpatient_pediatrics":
            raise ValueError("当前仅支持普通儿科门诊")
        return value


class OptimizationRequest(AnalysisRequest):
    time: ScenarioTime = "21:00"
    k: int = Field(ge=0)

    @field_validator("time")
    @classmethod
    def require_night_baseline(cls, value: str) -> str:
        if value != "21:00":
            raise ValueError("MCLP优化必须以工作日21:00为基线")
        return value
