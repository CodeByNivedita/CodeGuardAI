from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field


# Base model for strict schema validation
class StrictModel(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        validate_default=True,
    )


# Operation-specific parameters
class GitStatusParameters(StrictModel):
    pass


class CurrentBranchParameters(StrictModel):
    pass


# Operation-specific postconditions
class GitStatusPostcondition(StrictModel):
    kind: Literal["git_status"] = "git_status"


class CurrentBranchPostcondition(StrictModel):
    kind: Literal["current_branch"] = "current_branch"


# Common action request fields
class BaseActionRequest(StrictModel):
    schema_version: Literal[1] = 1

    action_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )


# Git status action request
class GitStatusRequest(BaseActionRequest):
    operation: Literal["git_status"]
    parameters: GitStatusParameters

    expected_postcondition: GitStatusPostcondition = Field(
        default_factory=GitStatusPostcondition
    )


# Current branch action request
class CurrentBranchRequest(BaseActionRequest):
    operation: Literal["current_branch"]
    parameters: CurrentBranchParameters

    expected_postcondition: CurrentBranchPostcondition = Field(
        default_factory=CurrentBranchPostcondition
    )


# Supported action request union
ActionRequest = Annotated[
    Union[
        GitStatusRequest,
        CurrentBranchRequest,
    ],
    Field(discriminator="operation"),
]
class ResolvedAction(StrictModel):
    schema_version: Literal[1] = 1

    action_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )

    operation: Literal["git_status", "current_branch"]

    adapter_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )

    arguments: tuple[str, ...] = Field(max_length=16)

    canonical_scope: str = Field(
        min_length=1,
        max_length=4096,
    )

    action_digest: str = Field(
        pattern=r"^[a-f0-9]{64}$",
    )