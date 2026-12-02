"""Typed Pydantic v2 request and response schemas for the API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from .db import ALLOWED_ROLES, ALLOWED_STATUS_TAGS


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)


class UserSummary(BaseModel):
    id: int
    username: str
    displayName: str
    role: Literal["admin", "buyer"]
    isActive: bool
    dailyLlmLimit: int
    llmUsedToday: int = 0
    createdAt: datetime
    lastLoginAt: datetime | None = None


class AuthMeResponse(BaseModel):
    authenticated: bool
    user: UserSummary | None = None
    llmConfigured: bool = False


class SupplierMarkIn(BaseModel):
    isFavorite: bool | None = None
    inComparison: bool | None = None
    statusTag: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=4000)

    @field_validator("statusTag")
    @classmethod
    def validate_status_tag(cls, value: str | None) -> str | None:
        if value is not None and value not in ALLOWED_STATUS_TAGS:
            raise ValueError("Недопустимый статус поставщика")
        return value


class SupplierMarkOut(BaseModel):
    supplierId: str
    isFavorite: bool
    inComparison: bool
    statusTag: str
    note: str
    updatedAt: datetime


class MarksResponse(BaseModel):
    marks: dict[str, SupplierMarkOut]


class AdminUserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    displayName: str = Field(default="", max_length=120)
    password: str = Field(min_length=6, max_length=128)
    role: str = Field(default="buyer")
    dailyLlmLimit: int = Field(default=5, ge=0, le=500)

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        if value not in ALLOWED_ROLES:
            raise ValueError("Роль должна быть admin или buyer")
        return value


class AdminUserUpdate(BaseModel):
    displayName: str | None = Field(default=None, max_length=120)
    password: str | None = Field(default=None, min_length=6, max_length=128)
    role: str | None = None
    isActive: bool | None = None
    dailyLlmLimit: int | None = Field(default=None, ge=0, le=500)

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str | None) -> str | None:
        if value is not None and value not in ALLOWED_ROLES:
            raise ValueError("Роль должна быть admin или buyer")
        return value


class AdminUserOut(UserSummary):
    favoritesCount: int = 0
    notesCount: int = 0
    comparisonCount: int = 0


class LlmAuditOut(BaseModel):
    id: int
    username: str
    candidateId: str
    candidateName: str
    provider: str
    model: str
    outcome: str
    llmStatus: str
    promptTokens: int
    completionTokens: int
    elapsedMs: int
    reason: str
    createdAt: datetime


class PromoteCandidateRequest(BaseModel):
    candidateId: str = Field(pattern=r"^prodexpo-[0-9]+$")


class PromoteCandidateResponse(BaseModel):
    candidateId: str
    outcome: dict[str, Any] | None = None
    status: str
    reason: str | None = None
    llmRemainingToday: int | None = None


class HealthResponse(BaseModel):
    ready: bool
    discoveryAvailable: bool
    refreshState: str
    authRequired: bool = True
    llmConfigured: bool = False


class AdminSupplierCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    city: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=1000)
    categories: list[str] = Field(default_factory=list, max_length=20)
    regions: list[str] = Field(default_factory=list, max_length=30)
    products: list[str] = Field(default_factory=list, max_length=60)
    minimum: str = Field(default="", max_length=240)
    price: str = Field(default="", max_length=240)
    delivery: str = Field(default="", max_length=400)
    documents: str = Field(default="", max_length=400)
    phone: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=160)
    website: str = Field(default="", max_length=320)
    sourceNote: str = Field(default="", max_length=500)


class HiddenSupplierOut(BaseModel):
    supplierId: str
    supplierName: str
    hiddenBy: str
    hiddenAt: datetime
