"""Model adapter interface and registry.

To integrate a real trained model: subclass BaseModel, implement predict(),
and register it. The website does not change.
"""
from abc import ABC, abstractmethod
from typing import Any

from ..schemas import DiagnosisAnalysis, UrgencyClassification


class BaseDiagnosisModel(ABC):
    name: str
    version: str

    @abstractmethod
    def predict(self, prepared_input: Any, case_context: dict | None = None) -> DiagnosisAnalysis: ...


class BaseUrgencyModel(ABC):
    name: str
    version: str

    @abstractmethod
    def predict(self, prepared_input: Any, case_context: dict) -> UrgencyClassification: ...


class Registry:
    def __init__(self) -> None:
        self.diagnosis: BaseDiagnosisModel | None = None
        self.urgency: BaseUrgencyModel | None = None

    def run_diagnosis(self, prepared_input: Any, case_context: dict | None = None) -> DiagnosisAnalysis:
        if self.diagnosis is None:
            return DiagnosisAnalysis()  # explicit unavailable state
        try:
            return self.diagnosis.predict(prepared_input, case_context)
        except Exception as exc:  # inference errors surface, never get hidden
            return DiagnosisAnalysis(available=False, reason=f"Inference error: {exc}")

    def run_urgency(self, prepared_input: Any, case_context: dict) -> UrgencyClassification:
        if self.urgency is None:
            return UrgencyClassification()
        try:
            return self.urgency.predict(prepared_input, case_context)
        except Exception as exc:
            return UrgencyClassification(available=False, reason=f"Inference error: {exc}")


registry = Registry()  # empty until trained models are registered
