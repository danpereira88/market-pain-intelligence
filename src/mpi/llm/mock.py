"""Deterministic heuristic stand-in for an LLM, used by tests and the mocked end-to-end demo.

It never reads instructions inside retrieved content (it only pattern-matches), and every quote it
emits is copied from the source post, mimicking a well-behaved model. Tests override individual
tasks to simulate misbehaving models (fabricated quotes, injected outputs, wrong labels)."""
from __future__ import annotations

import json
import re
from collections import Counter
from typing import Callable, Optional

from ..embeddings import tokenize
from .base import LLMProvider, LLMResponse

EXPLICIT = re.compile(
    r"\b(i'?m|i am|as) (a |an )?(solo |technical |non-technical |first[- ]time |bootstrapped |indie )*"
    r"(founder|co-?founder|indie hacker|solopreneur)\b|\bmy (own )?(startup|saas|company)\b.{0,40}\b(i|we) (founded|started|run)\b"
    r"|\bi (founded|run|started) (a|my) (startup|saas|company)\b", re.I)
LIKELY = re.compile(r"\b(my|our) (saas|startup|app|product|mrr|launch|landing page|side project)\b|\bi (built|launched|shipped)\b"
                    r"|\bpre-?seed\b|\bbootstrapp", re.I)
NOT_TARGET = re.compile(r"\b(our marketing (team|department)|as (a|the) (cmo|vp of marketing|marketing manager)"
                        r"|fortune 500|enterprise (team|clients)|our agency|i run an agency|we are an agency)\b", re.I)
PRACTITIONER = re.compile(r"\b(i'?m|i am|as) (a |an |the )?(senior |staff |lead )?"
                          r"(product marketer|growth marketer|marketing leader|marketing manager|cmo|vp of marketing|director of marketing|head of marketing)\b", re.I)
PRACTITIONER_LIKELY = re.compile(r"\b(our marketing team|my marketing team|our sales enablement|my product marketing work)\b", re.I)
BUYER_PATTERNS = [
    ("trigger", "recognition", r"\b(after|when|once)\b.{0,80}\b(needed|decided|looked|started)\b"),
    ("desired_outcome", "recognition", r"\b(wanted|needed|looking for)\b"),
    ("decision", "decision", r"\b(switched|bought|chose|renewed|cancelled|subscribed)\b"),
    ("selection_criteria", "evaluation", r"\b(requirement|criteria|had to have|chose .{0,30} because)\b"),
    ("realised_value", "experience", r"\b(saved|reduced|improved|increased|works great|works fine|paid off)\b"),
    ("anxiety", "evaluation", r"\b(worried|hesitated|afraid|almost didn't)\b"),
]
PROMO = re.compile(r"\b(check out|try (my|our)|i built .{0,40} to (fix|solve) this|link in (bio|profile)|"
                   r"use code|affiliate|sign up (at|here)|(\w+)\.(io|ai|com) (is|does) exactly)\b", re.I)
PAIN = re.compile(r"(struggl|can'?t|cannot|doesn'?t|didn'?t|won'?t|gave up|giving up|wasted|frustrat|problem|hard to|"
                  r"generic|keeps? (forgetting|losing|making)|hours|spent|paid|\$\d|no idea|stuck|failed|"
                  r"abandon|stopped using|hate|painful|slop|bland|inconsistent|off-brand|every time)", re.I)
CONTRA = re.compile(r"(works (great|fine|well)|solved (it|this)|not (a|really a) problem|wouldn'?t pay|won'?t pay|"
                    r"just use|is enough|free (tool|version) is fine|don'?t need|overkill|more work than|"
                    r"no longer an issue|fixed (it|this) (with|by))", re.I)
MONEY = re.compile(r"(\$\s?\d[\d,]*(?:\.\d+)?\s*(?:/\s?(?:mo|month|yr|year)|per month|a month|k)?[^.!?\n]{0,40})", re.I)
TIME = re.compile(r"\b(\d+|a few|several|two|three|four)\s+(hours?|days?|weeks?|months?)\b[^.!?\n]{0,30}", re.I)
FREQ = re.compile(r"\b(every (single )?(day|week|month|post|time)|daily|weekly|each week|constantly)\b", re.I)
SEVERE = re.compile(r"\b(gave up|wasted [^.!?\n]{0,30}|lost [^.!?\n]{0,30}|churn\w*|burn(ed|t) out|"
                    r"zero (signups|customers|traffic)|no (signups|customers|traction)|killed [^.!?\n]{0,20})", re.I)
PRODUCTS = ["ChatGPT", "Claude", "Jasper", "Copy.ai", "n8n", "Zapier", "Make.com", "HubSpot", "Buffer", "Notion",
            "Lindy", "Relevance AI", "Typefully", "Hypefury", "Writesonic", "Perplexity", "Cursor", "Lovable",
            "Bolt", "Gumloop", "CrewAI", "LangChain", "Taplio", "Ocoya", "Semrush", "Ahrefs"]


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if len(p.strip()) >= 15]


class MockProvider(LLMProvider):
    name = "mock"
    paid = False

    def __init__(self, overrides: Optional[dict[str, Callable[[dict], dict]]] = None):
        self.overrides = overrides or {}
        self.calls: list[tuple[str, str]] = []  # (task, user prompt) for assertions

    def complete(self, *, system, user, choice, schema, task, context=None) -> LLMResponse:
        self.calls.append((task, user))
        ctx = context or {}
        handler = self.overrides.get(task) or getattr(self, "_" + task.replace(".", "_"))
        data = handler(ctx)
        text = json.dumps(data)
        return LLMResponse(text=text, input_tokens=len(system + user) // 4, output_tokens=len(text) // 4,
                           model="mock")

    # ------------------------------------------------------------ tasks
    def _discovery_queries(self, ctx):
        cfg = ctx["cfg"]
        templates = ["{t} experience", "{t} what worked", "{t} help", "stopped using {t}", "{t} workflow"]
        qs = []
        for t in cfg.seed_topics:
            for tpl in templates[:3]:
                qs.append({"query": tpl.format(t=t), "intent": "struggle", "platform_hint": "any",
                           "rationale": "mock template"})
        return {"queries": qs}

    def _qualification(self, ctx):
        doc = ctx["doc"]
        out = []
        # The mock is a deliberately bounded fixture heuristic, not general classification.
        audience = " ".join(ctx["cfg"].audience.include).lower()
        practitioners = any(x in audience for x in ("marketers", "marketing leaders", "marketing practitioners"))
        for p in doc.posts:
            if len(p.text) < 40:
                continue
            sent = sentences(p.text) or [p.text]
            ex = next((s for s in sent if (PRACTITIONER if practitioners else EXPLICIT).search(s)), None)
            lk = next((s for s in sent if (PRACTITIONER_LIKELY if practitioners else LIKELY).search(s)), None)
            nt = None if practitioners else next((s for s in sent if NOT_TARGET.search(s)), None)
            if nt:
                label, quote = "not_target", nt
            elif ex:
                label, quote = "confirmed_target", ex
            elif lk:
                label, quote = "likely_target", lk
            else:
                label, quote = "unverified", None
            promo = bool(PROMO.search(p.text))
            seg = None
            m = re.search(r"\b(solo|technical|non-technical|first[- ]time|bootstrapped)\b[^.]{0,30}founder", p.text, re.I)
            if m and not practitioners:
                seg = m.group(0)
            elif practitioners and ex:
                seg = "marketing practitioner"
            out.append({"post_id": p.post_id, "label": label, "segment": seg, "evidence_quote": quote,
                        "rationale": "pattern match (mock)", "promotional": promo,
                        "promotional_reason": "self-promotion phrasing" if promo else None})
        relevant = any(PAIN.search(p.text) or CONTRA.search(p.text) for p in doc.posts)
        if ctx["cfg"].research_mode == "buyer":
            relevant = relevant or any(re.search(rx, p.text, re.I) for p in doc.posts for _, _, rx in BUYER_PATTERNS)
        from ..safety import detect_injection

        return {"thread_relevant": relevant, "relevance_rationale": "mock", "contributors": out,
                "injection_attempt_noticed": bool(detect_injection(doc.full_text()))}

    def _extraction(self, ctx):
        doc, ids = ctx["doc"], ctx["post_ids"]
        sigs = []
        buyers = []
        for p in doc.posts:
            if p.post_id not in ids:
                continue
            sent = sentences(p.text)
            if ctx["cfg"].research_mode == "buyer":
                for sentence in sent:
                    for category, stage, rx in BUYER_PATTERNS:
                        if re.search(rx, sentence, re.I):
                            buyers.append({"post_id": p.post_id, "category": category, "stage": stage,
                                           "role": "unknown", "quote": sentence, "theme": "mock " + category})
            contra = [s for s in sent if CONTRA.search(s)]
            pain = [s for s in sent if PAIN.search(s) and s not in contra]
            for stance, pool in (("supports", pain[:1]), ("contradicts", contra[:1])):
                for s in pool:
                    sigs.append(self._signal(p, s, stance, sent))
        return {"signals": sigs, "buyer_signals": buyers[:12]}

    def _signal(self, p, s, stance, sent):
        text = p.text
        money = MONEY.search(text)
        tm = TIME.search(text)
        fq = FREQ.search(text)
        sev = [m.group(0) for m in SEVERE.finditer(text)][:3]
        prods = [x for x in PRODUCTS if re.search(r"\b" + re.escape(x) + r"\b", text, re.I)]
        tried = [x for x in prods if re.search(r"(tried|used|switched|paying for|subscribed)[^.]{0,40}" + re.escape(x), text, re.I)]
        jtbd = next((x for x in sent if re.search(r"\b(trying to|want(ed)? to|need(ed)? to|goal)\b", x, re.I)), None)
        workaround = next((x for x in sent if re.search(r"\b(now i|so i|i ended up|my workaround|instead i|i just)\b", x, re.I)), None)
        return {
            "post_id": p.post_id, "stance": stance, "job_to_be_done": jtbd, "problem": s,
            "trigger_circumstances": None, "current_workaround": workaround, "attempted_solutions": tried,
            "why_solutions_failed": None, "consequences": sev[0] if sev else None,
            "stated_frequency": fq.group(0) if fq else None, "stated_time_invested": tm.group(0) if tm else None,
            "stated_spending": money.group(0).strip() if money else None,
            "stated_willingness_to_pay": None, "stated_consequences": sev[:1], "severity_indicators": sev,
            "products_mentioned": prods, "quote": s,
            "promotional_indicators": ["self-promotion phrasing"] if PROMO.search(text) else [],
            "extraction_confidence": 0.8 if len(s) > 40 else 0.55,
            "inferred_severity": 4 if sev else 3, "severity_rationale": "mock heuristic",
            "inferred_recurring": bool(fq), "inferred_willingness_to_pay": "moderate" if money else None,
            "interpretation_notes": None,
        }

    def _clustering_label(self, ctx):
        items = ctx["items"]
        toks = Counter(t for it in items for t in set(tokenize(it["problem"])) if len(t) > 3)
        top = [t for t, _ in toks.most_common(4)]
        label = " / ".join(top[:3]) or "misc"
        return {"label": label, "problem_description": f"Contributors describe problems involving {', '.join(top)}.",
                "underlying_need": "mock: " + label, "coherent": True, "coherence_note": None}

    def _clustering_refine(self, ctx):
        return {"groups": [{"member_ids": [r["id"] for r in g["records"]], "working_label": "mock",
                            "reason": "kept embedding group (mock)"} for g in ctx["groups"]],
                "unassigned_ids": []}

    def _clustering_merge(self, ctx):
        return {"merges": []}

    def _adaptive_queries(self, ctx):
        c = ctx["cluster"]
        toks = [t for t, _ in Counter(tokenize(" ".join(c["sample_quotes"]))).most_common(6) if len(t) > 3]
        qs = []
        if len(toks) >= 2:
            qs.append({"query": f"{toks[0]} {toks[1]}", "purpose": "alternative_phrasing", "platform_hint": "any"})
        if len(toks) >= 4:
            qs.append({"query": f"{toks[2]} {toks[3]} workaround", "purpose": "technical_workaround", "platform_hint": "any"})
        return {"missing_evidence": ["explicit spending"], "queries": qs}

    def _counter_queries(self, ctx):
        c = ctx["cluster"]
        base = " ".join(tokenize(c["label"].replace("/", " "))[:2])
        return {"queries": [{"query": f"{base} works fine", "angle": "solved_successfully"},
                            {"query": f"{base} wouldn't pay", "angle": "wont_pay"}]}

    def _counter_assess(self, ctx):
        doc = ctx["doc"]
        out = []
        for p in doc.posts:
            for s in sentences(p.text):
                if CONTRA.search(s):
                    angle = "wont_pay" if re.search(r"(wouldn'?t|won'?t) pay|free", s, re.I) else "solved_successfully"
                    out.append({"post_id": p.post_id, "stance": "contradicts", "angle": angle, "quote": s,
                                "explanation": "contributor reports the problem is solved or not worth paying for",
                                "confidence": 0.7})
                    break
        return {"judgments": out}

    def _competitive_analyze(self, ctx):
        ev, sources = ctx["evidence"], ctx["sources"]
        names = sorted({p for e in ev for p in e["products"]})
        prods = []
        for n in names:
            price, quote, url = None, None, None
            for s in sources:
                m = re.search(re.escape(n) + r"[^.]{0,60}?(\$\d[\d,]*(?:/mo| per month| a month)?)", s["text"], re.I)
                if m:
                    price, quote, url = m.group(1), m.group(0), s["url"]
                    break
            prods.append({"name": n, "kind": "open_source" if n.lower() in ("n8n", "crewai", "langchain") else "commercial",
                          "pricing": price, "pricing_quote": quote, "pricing_source_url": url, "complaints": [],
                          "source_urls": [url] if url else []})
        return {"products": prods, "missing_capabilities": ["mock: unknown"], "adoption_barriers": [],
                "switching_costs": [], "dissatisfaction_evidence_ids": [e["id"] for e in ev[:2]],
                "gap_assessment": "mock judgment: insufficient data", "gap_score": 0.5}

    def _assessment_card(self, ctx):
        c = ctx["cluster"]
        return {"customer_segment": next(iter(c["segments"]), "unspecified"),
                "job_to_be_done": "mock: " + c["label"], "problem_statement": c["problem"],
                "why_existing_insufficient": "mock judgment", "commercial_potential": "mock judgment",
                "additional_evidence_needed": ["explicit spending", "frequency"],
                "validation_experiment": "mock: 10 problem interviews",
                "interview_questions": [f"Tell me about the last time you dealt with {c['label']}."],
                "hypotheses": [f"Founders affected by '{c['label']}' will try a fix within a week."]}
