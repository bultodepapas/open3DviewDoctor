"""Stage 9: plain-language text from the fidelity report, and from nothing else."""

from .checker import Verdict, Violation, check
from .exchange import ExchangePending, FileExchangeProvider
from .facts import Facts, FactsError, build_facts, table_problem
from .provider import (
    ExplainRequest,
    ExplainResponse,
    Provider,
    ResponseInvalid,
    ResponseSegment,
    build_request,
    parse_response,
)
from .service import Explanation, explain, finish_exchange, prepare_exchange
from .templates import TemplateProvider

__all__ = [
    "ExchangePending",
    "ExplainRequest",
    "ExplainResponse",
    "Explanation",
    "Facts",
    "FactsError",
    "FileExchangeProvider",
    "Provider",
    "ResponseInvalid",
    "ResponseSegment",
    "TemplateProvider",
    "Verdict",
    "Violation",
    "build_facts",
    "build_request",
    "check",
    "explain",
    "finish_exchange",
    "parse_response",
    "prepare_exchange",
    "table_problem",
]
