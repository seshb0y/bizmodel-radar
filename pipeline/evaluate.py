"""Прогон одной модели через все этапы. Статусы: scored / rejected / unverified."""
from . import common, stages
from .scoring import confidence_score, rank_reason, risk_score, to_score, total


def evaluate(m, cfg, ask_fn, search_fn):
    f = stages.run_filter(m, cfg, ask_fn, search_fn)
    if f is None:
        return {"model": m, "status": "unverified", "stage": "filter"}
    if not f["passed"]:
        return {"model": m, "status": "rejected", "filter": f}

    critic = stages.run_critic(m, cfg, ask_fn, search_fn)
    if critic is None:
        return {"model": m, "status": "unverified", "stage": "critic"}
    k = cfg["verifier"]["top_k"]
    verify = stages.run_verifier(m["id"], stages.verifier_input(critic, k), cfg, ask_fn, search_fn)
    score = stages.run_score(m, cfg, ask_fn, search_fn)
    if score is None:
        return {"model": m, "status": "unverified", "stage": "score"}

    verdicts = verify["results"] if verify else []
    by_index = {v["claim_index"]: v for v in verdicts}
    top = sorted(critic["claims"], key=lambda c: -to_score(c.get("severity"), 5))[:k]
    scores = {key: to_score(score["scores"][key]["score"], 1) for key in cfg["llm_criteria"]}
    scores["risk"] = risk_score(top, verdicts)
    scores["data_confidence"] = confidence_score([f["analog"], *f["criteria"], *critic["claims"], *verdicts,
                                                  *score["scores"].values()])
    return {
        "model": m, "status": "scored", "filter": f, "critic": critic, "score": score,
        "top": [{**c, "verdict": by_index.get(i)} for i, c in enumerate(top)],
        "verify_ok": verify is not None, "scores": scores, "total": total(scores, cfg["weights"]),
        "why": rank_reason(scores, cfg["weights"], cfg["labels"]),
    }


def safe_evaluate(m, cfg, ask_fn, search_fn):
    """Одна модель не должна ронять весь прогон."""
    try:
        return evaluate(m, cfg, ask_fn, search_fn)
    except Exception as e:  # noqa: BLE001
        common.log("evaluate_error", item=m["id"], error=str(e)[:300])
        return {"model": m, "status": "unverified", "stage": "error"}
