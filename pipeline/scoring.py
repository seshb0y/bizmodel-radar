"""Чистые функции оценки. Веса приходят из config.yaml."""
SOLID_METHODS = {"первоисточник", "расчёт"}


def to_score(value, default):
    """Мусор от модели → целое 1..5."""
    try:
        return max(1, min(5, int(float(value))))
    except (TypeError, ValueError, OverflowError):
        return default


def enforce_url(passport, allowed_urls):
    """URL не из выдачи поиска → утверждение считается суждением модели с низкой уверенностью."""
    if passport.get("status") == "противоречие":  # решение №2: противоречие решает человек
        passport = {**passport, "method": "нужен человек", "confidence": "низкая"}
    from .discover import clean_date
    passport = {**passport, "date": clean_date(passport.get("date"))}
    url = passport.get("source_url", "")
    if url and url in allowed_urls:
        return passport
    method = "нужен человек" if passport.get("method") == "нужен человек" else "суждение модели"
    return {**passport, "source_url": "", "url_rejected": url, "method": method, "confidence": "низкая", "date": ""}


def risk_score(top_claims, verdicts):
    """Обратная шкала: 6 − средняя серьёзность неопровергнутых рисков, в пределах 1..5."""
    refuted = {v["claim_index"] for v in verdicts
               if v.get("status") == "опровергнуто" and isinstance(v.get("claim_index"), int)
               and v["claim_index"] in range(len(top_claims))}
    severities = [to_score(c.get("severity"), 5) for i, c in enumerate(top_claims) if i not in refuted]
    if not severities:
        return 5.0
    return round(max(1.0, min(5.0, 6 - sum(severities) / len(severities))), 2)


def confidence_score(passports):
    """1 + 4 × доля утверждений из первоисточника/расчёта с уверенностью не «низкая»."""
    if not passports:
        return 1.0
    solid = sum(1 for p in passports if p.get("method") in SOLID_METHODS and p.get("confidence") != "низкая")
    return round(1 + 4 * solid / len(passports), 2)


def total(scores, weights):
    return round(sum(weights[k] * scores[k] for k in weights) / sum(weights.values()), 2)


def _lc(label):
    return label[:1].lower() + label[1:] if label[1:2].islower() else label


def rank_reason(scores, weights, labels):
    """«Почему это место» — из вклада критериев, без LLM: два самых сильных и самый слабый."""
    by_pull = sorted(weights, key=lambda k: -(scores[k] - 3) * weights[k])
    strong = [k for k in by_pull[:2] if scores[k] >= 4]
    weak = by_pull[-1] if scores[by_pull[-1]] <= 2.5 else None
    fmt = lambda k: f"{_lc(labels[k])} ({round(scores[k], 1):g} из 5)"
    parts = []
    if strong:
        parts.append("сильные стороны: " + ", ".join(fmt(k) for k in strong))
    if weak:
        parts.append("слабое место: " + fmt(weak))
    return "; ".join(parts) or "все критерии средние"
