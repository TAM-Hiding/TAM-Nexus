"""Compact v2 model view. Only the retained, approved v1 input resolves evidence."""

from . import demo_disclosure, model_adapter, reasoning
from .storage import encode

FAILURES = model_adapter.RESPONSE_FAILURES | {
    "model_invalid_schema", "model_invalid_invocation", "model_unknown_evidence",
    "model_ambiguous_evidence", "model_missing_evidence", "model_invalid_profile",
    "model_invalid_text", "model_hypothesis_limit", "model_invalid_reasoning",
}

INSTRUCTIONS = (
    "Compare the two HERO-CAD test exits. E2 is a deliberately modified control. "
    "An exit code cannot identify the fault. Give one testable hypothesis if supported. "
    "Return JSON only: version 2, invocation from input, hypotheses, experiment. "
    "Each hypothesis needs explanation, supporting and contradictory lists of IDs (E1 or E2), "
    "uncertainty and verification. Cite both observations when comparing them. "
    "Use [] when no contradictory evidence exists. Use short plain single-line strings. "
    "Experiment is null or one read-only proposal with profile, purpose, value and evidence IDs "
    "including E1. You cannot execute, approve or change anything."
)


def references(request):
    """Order by pinned subject role, independent of the observation list's order."""
    demo_disclosure.validate(request, seconds=request["limits"]["seconds"])
    by_work = {ref["work"]: ref for ref in request["evidence"]}
    return {f"E{i}": dict(by_work[subject["work"]])
            for i, subject in enumerate(request["handoff"]["investigations"], 1)}


def _object(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def schema(request):
    """A fresh llama.cpp response grammar for this invocation, never an authority check."""
    labels = list(references(request))
    text = {"type": "string", "minLength": 1, "maxLength": 600}
    citations = {"type": "array", "items": {"enum": labels}, "minItems": 1, "maxItems": len(labels)}
    hypothesis = _object(explanation=text, supporting=citations, contradictory=dict(citations, minItems=0),
                         uncertainty=text, verification=text)
    experiment = _object(profile={"enum": request["profiles"]}, purpose=text, value=text, evidence=citations)
    return _object(version={"const": 2}, invocation={"const": request["invocation"]},
                   hypotheses={"type": "array", "items": hypothesis, "maxItems": reasoning.MAX_HYPOTHESES},
                   experiment={"anyOf": [{"type": "null"}, experiment]})


def prepare(request, *, max_tokens=model_adapter.MAX_TOKENS):
    if type(max_tokens) is not int or not 1 <= max_tokens <= model_adapter.MAX_TOKENS:
        raise ValueError("invalid_generation_limit")
    refs = references(request)
    by_work = {obs["reference"]["work"]: obs for obs in request["handoff"]["observations"]}
    observations = {}
    for label, ref in refs.items():
        observed = by_work[ref["work"]]
        observations[label] = {"role": "baseline" if label == "E1" else "negative control",
                               "exit": observed["exit_status"], "outcome": observed["outcome"],
                               "source_unchanged": observed["source_unchanged"],
                               "limitations": observed["limitations"]}
    view = {"version": 2, "invocation": request["invocation"], "objective": request["objective"],
            "test": by_work[request["investigation"]]["test"], "observations": observations,
            "profiles": request["profiles"], "proposal_target": "E1"}
    user = encode(view)
    # Conservative byte-BPE bound on the approved Qwen ChatML template, before any disclosure.
    rendered = f"<|im_start|>system\n{INSTRUCTIONS}<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n"
    if "<|" in user or len(rendered.encode("utf-8")) + max_tokens > model_adapter.CONTEXT_TOKENS:
        raise ValueError("model_input_too_large")
    body = encode({"model": model_adapter.MODEL_ALIAS, "stream": False, "temperature": 0,
                   "max_tokens": max_tokens, "messages": [
                       {"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": user}],
                   "response_format": {"type": "json_schema", "json_schema": {
                       "name": "nexus_reasoning_v2", "strict": True, "schema": schema(request)}}}).encode("ascii")
    if len(body) > model_adapter.MAX_BODY:
        raise ValueError("model_input_too_large")
    return body


def _fields(record, names):
    if type(record) is not dict:
        raise ValueError("model_incorrect_type")
    if record.keys() & {"command", "execute", "approval", "shell", "tool_calls", "permissions", "grant"}:
        raise ValueError("model_unsupported_execution")
    expected = set(names.split())
    if expected - record.keys():
        raise ValueError("model_missing_field")
    if record.keys() - expected:
        raise ValueError("model_unexpected_content")


def _resolve(labels, refs, *, required=True):
    if type(labels) is not list or any(type(label) is not str for label in labels):
        raise ValueError("model_incorrect_type")
    if required and not labels:
        raise ValueError("model_missing_evidence")
    if any(label not in refs for label in labels):
        raise ValueError("model_unknown_evidence")
    if len(set(labels)) != len(labels):
        raise ValueError("model_ambiguous_evidence")
    return [dict(refs[label]) for label in labels]


def _check_text(record, names):
    for name in names:
        if type(record[name]) is not str:
            raise ValueError("model_incorrect_type")
        if not 0 < len(record[name]) <= 600 or not record[name].isprintable() or not record[name].strip():
            raise ValueError("model_invalid_text")


def parse(request, raw, metadata=None, *, max_tokens=model_adapter.MAX_TOKENS,
          context_tokens=model_adapter.CONTEXT_TOKENS):
    """Resolve an untrusted completion only against the caller's retained invocation."""
    refs = references(request)
    if metadata is None:
        metadata = model_adapter.measurements(request["limits"]["seconds"])
    content = model_adapter.completion(raw, metadata, max_tokens=max_tokens, context_tokens=context_tokens)
    result = model_adapter.parse_json(content.encode("utf-8"), reasoning.MAX_OUTPUT)
    _fields(result, "version invocation hypotheses experiment")
    if type(result["version"]) is not int or result["version"] != 2:
        raise ValueError("model_invalid_schema")
    if type(result["invocation"]) is not int or result["invocation"] != request["invocation"]:
        raise ValueError("model_invalid_invocation")
    if type(result["hypotheses"]) is not list:
        raise ValueError("model_incorrect_type")
    if len(result["hypotheses"]) > reasoning.MAX_HYPOTHESES:
        raise ValueError("model_hypothesis_limit")
    for hypothesis in result["hypotheses"]:
        _fields(hypothesis, "explanation supporting contradictory uncertainty verification")
        _check_text(hypothesis, ("explanation", "uncertainty", "verification"))
        hypothesis["supporting"] = _resolve(hypothesis["supporting"], refs)
        hypothesis["contradictory"] = _resolve(hypothesis["contradictory"], refs, required=False)
        if any(ref in hypothesis["supporting"] for ref in hypothesis["contradictory"]):
            raise ValueError("model_ambiguous_evidence")
    experiment = result["experiment"]
    if experiment is not None:
        _fields(experiment, "profile purpose value evidence")
        _check_text(experiment, ("profile", "purpose", "value"))
        if experiment["profile"] not in request["profiles"]:
            raise ValueError("model_invalid_profile")
        experiment["evidence"] = _resolve(experiment["evidence"], refs)
        if refs["E1"] not in experiment["evidence"]:
            raise ValueError("model_missing_evidence")
        experiment["target"] = request["investigation"]
    result.update(schema="nexus.reasoning-output", version=1)
    try:
        reasoning.validate(request, result, seconds=request["limits"]["seconds"])
    except ValueError as exc:
        if str(exc) == "reasoning_size_exceeded":
            raise ValueError("model_output_too_large") from None
        raise ValueError("model_invalid_reasoning") from None
    return result, metadata
