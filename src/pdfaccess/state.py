"""The one record every node reads and writes."""
import operator
from typing import Annotated, Optional, TypedDict


class Issue(TypedDict):
    id: str           # stable key, for example "verapdf:7.1-8" or "agent:chart-descriptions-pending"
    source: str       # "verapdf" or "agent"
    description: str
    count: int
    fixable: bool     # True when a deterministic node can repair it


class AgentState(TypedDict, total=False):
    # inputs
    input_path: str
    out_dir: str
    work_dir: str
    lang: Optional[str]          # None means detect it
    max_attempts: int
    describe: bool               # False turns the chart-description step off
    model: str                   # vision model name for Ollama (default: qwen3-vl:4b-instruct)
    ollama_host: str             # where Ollama listens (default: http://localhost:11434)
    errors_db: str               # path of the local error database; not set means no database
    # progress
    working_pdf: str
    pages: int
    scanned_pages: list
    ocr_pages: list              # scanned pages that OCR really read
    attempts: int
    last_repair_ids: list
    fixable_ids: list
    placeholders_pending: int
    agent_issues: list           # things the agent knows it could not fix
    validator_issues: list       # what veraPDF reported
    validated: Optional[bool]    # None means the validator was not available
    language_note: str
    title_note: str
    coverage: dict               # how well the ORIGINAL was already tagged (nodes/coverage.py); its "verdict" feeds route_by_coverage
    # plain-language log, appended to by every node
    notes: Annotated[list, operator.add]
    # outputs
    output_pdf: str
    output_report: str
    drawn_chart_pages: list      # pages that may hold a drawn (vector) chart; reported, not described, in v1
    faint_text_pages: list       # pages with text that may be too faint to read; reported, colours not changed
    colour_only_chart_pages: list  # drawn-chart pages whose series differ only by colour; reported, chart not changed
    images: list                 # pictures found per page, with positions
    failed_charts: list          # (page, step, error type, description): pictures that hit an unexpected error
    charts_described: int        # how many descriptions the model-based step wrote
    checks: list                 # plain sentences from the report-only checks (review_checks.py), for "Please check"
    review: list                 # (page, printed page or None, heading above, which picture, place on the page, why) for each figure a person should look at, for the report
