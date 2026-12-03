"""Pydantic response schemas for APIForge AI endpoints."""

from pydantic import BaseModel


class RootResponse(BaseModel):
    """Response model for the root service endpoint."""

    message: str
    status: str


class HealthResponse(BaseModel):
    """Response model for the health check endpoint."""

    status: str
    application: str


class StatusResponse(BaseModel):
    """Response model for detailed subsystem status."""

    application: str
    backend: str
    ai_engine: str
    workflow: str


class ErrorResponse(BaseModel):
    """Standardized API error payload."""

    error: str
    detail: str
