"""AI service contract.

Rule: a module that has no trained model reports available=False with a reason.
Nothing in this file or its callers may invent predictions or confidence values.
"""
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class ProcessingStatus(str, Enum):
    uploaded = "uploaded"
    validating = "validating"
    preparing_images = "preparing_images"
    running_analysis = "running_analysis"
    processing_results = "processing_results"
    completed = "completed"
    failed = "failed"


class Prediction(BaseModel):
    label: str
    score: float = Field(ge=0.0, le=1.0)  # only ever set by a real model


class DiagnosisAnalysis(BaseModel):
    available: bool = False
    reason: Optional[str] = "Diagnosis model is not currently available."
    model_name: Optional[str] = None
    model_version: Optional[str] = None
    task: Optional[str] = None
    predictions: list[Prediction] = []
    uncertainty: Optional[float] = None
    explanation: Optional[Any] = None  # e.g. heatmap reference, if the model supports it
    limitations: list[str] = []


class UrgencyClassification(BaseModel):
    available: bool = False
    reason: Optional[str] = "Urgency classification model is not currently available."
    category: Optional[str] = None  # configurable: Priority Review / Routine Review / Insufficient Information
    confidence: Optional[float] = None
    explanation: Optional[Any] = None
    disclaimer: str = (
        "Experimental research output. Not a validated clinical triage decision."
    )


class PreprocessingInfo(BaseModel):
    available: bool = False
    status: Optional[str] = None
    quality_notes: list[str] = []  # image quality only; not a diagnosis


class FileReport(BaseModel):
    file_id: int
    name: str
    kind: str
    status: str  # inspected | unsupported | error
    details: dict = {}
    quality_notes: list[str] = []
    notes: list[str] = []


class AnalysisResult(BaseModel):
    case_id: str
    processing_status: ProcessingStatus
    files: list[FileReport] = []
    model_version: Optional[str] = None
    diagnosis_analysis: DiagnosisAnalysis = DiagnosisAnalysis()
    urgency_classification: UrgencyClassification = UrgencyClassification()
    preprocessing: PreprocessingInfo = PreprocessingInfo()
    processing_errors: list[str] = []
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
