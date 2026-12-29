"""What the API takes and returns."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

Status = Literal[
    "waiting", "in_progress", "waiting_for_signoff", "decided", "left_for_handler"
]
TodoStatus = Literal["to_do", "in_progress", "done", "left_for_handler"]
Outcome = Literal["approve", "decline", "refer"]
StepKind = Literal["tool_call", "tool_result", "message", "failure"]
Dollars = Annotated[
    float, Field(ge=0, allow_inf_nan=False), AfterValidator(lambda v: round(v, 2))
]


class Item(BaseModel):
    description: str
    category: str
    amount: float


class Document(BaseModel):
    name: str
    type: str
    content: str


class Trip(BaseModel):
    destination: str
    departs_on: str
    returns_on: str
    trip_cost: float


class Policy(BaseModel):
    policy_id: str
    plan: str
    add_ons: list[str]
    purchased_on: str
    sold_through: str
    trip: Trip
    travelers: list[str]
    status: str


class PreviousClaim(BaseModel):
    claim_id: str
    filed_on: str
    incident_date: str
    claim_type: str
    summary: str
    outcome: str
    amount_paid: float


class Decision(BaseModel):
    decision: Outcome
    payout: float
    reason: str
    policy_section: str
    decided_at: str


class Payment(BaseModel):
    amount: float
    paid_at: str
    signed_off_by: str | None


class Failure(BaseModel):
    reason: str
    failed_at: str


class ClaimSummary(BaseModel):
    claim_id: str
    customer_name: str
    claim_type: str
    summary: str
    submitted_on: str
    amount_claimed: float
    status: Status
    decision: Outcome | None
    payout: float | None


class Claim(BaseModel):
    claim_id: str
    customer_name: str
    claim_type: str
    submitted_on: str
    incident_date: str
    incident_location: str
    summary: str
    story: str
    items: list[Item]
    amount_claimed: float
    documents: list[Document]
    policy: Policy
    previous_claims: list[PreviousClaim]
    status: Status
    decision: Decision | None
    payment: Payment | None
    failures: list[Failure]


class Step(BaseModel):
    step_id: int
    kind: StepKind
    text: str
    created_at: str


class Handler(BaseModel):
    handler_id: str
    name: str


class Instructions(BaseModel):
    queue: str
    claim: str


class SectionSummary(BaseModel):
    document: str
    number: int
    title: str
    topics: list[str]


class Section(BaseModel):
    document: str
    number: int
    title: str
    text: str


class Todo(BaseModel):
    text: str
    status: TodoStatus


class Run(BaseModel):
    run_id: int
    max_claims: int
    started_at: str
    finished_at: str | None
    summary: str | None
    todos: list[Todo]


class NewAttempt(BaseModel):
    thread_id: str


class NewFailure(BaseModel):
    reason: str


class NewRelease(BaseModel):
    reason: str


class NewRun(BaseModel):
    max_claims: int = Field(ge=1)


class NewTodos(BaseModel):
    todos: list[Todo]


class RunSummary(BaseModel):
    summary: str


class NewStep(BaseModel):
    kind: StepKind
    text: str


class NewDecision(BaseModel):
    decision: Outcome
    payout: Dollars
    reason: str
    policy_section: str


class NewPayment(BaseModel):
    amount: Dollars


class SignOff(BaseModel):
    handler_id: str
