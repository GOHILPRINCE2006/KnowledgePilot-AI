import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models.organization import OrganizationRole

# PostgreSQL text columns cannot store NUL characters.
DepartmentName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150, pattern=r"^[^\x00]*$")
]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=1000, pattern=r"^[^\x00]*$")
]


class DepartmentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: DepartmentName
    description: Description | None = None


class DepartmentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: DepartmentName | None = None
    description: Description | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Provide a name or description.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Department name cannot be null.")
        return self


class DepartmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class DepartmentListResponse(BaseModel):
    items: list[DepartmentRead]
    total: int
    limit: int
    offset: int


class DepartmentManagerAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    membership_ids: list[uuid.UUID] = Field(min_length=1)


class DepartmentManagerRead(BaseModel):
    membership_id: uuid.UUID
    full_name: str
    email: str | None


class DepartmentManagersRead(BaseModel):
    organization_id: uuid.UUID
    department_id: uuid.UUID
    items: list[DepartmentManagerRead]


class DepartmentMemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    full_name: str
    email: str
    role: OrganizationRole
    joined_at: datetime


class DepartmentMemberListResponse(BaseModel):
    organization_id: uuid.UUID
    department_id: uuid.UUID
    items: list[DepartmentMemberRead]
    total: int
    limit: int
    offset: int
