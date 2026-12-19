"""
News reader for the news-trading accounts (a copy lives in trading/news.py; keep them the same).

Headlines come from Alpaca's news feed (Benzinga), which is included with the Alpaca account at
no extra cost. Each headline (plus its short summary) is sorted into event types by keyword
rules - no paid AI service - and scored: positive events add, negative events subtract.

Event types:
  earnings   beat estimates, record results, raised guidance
  analyst    upgrade, price target raised, initiated at buy/outperform
  deal       agreed to be acquired / buyout / takeover offer, big contract, partnership
  approval   FDA or other regulator approval / clearance
  buyback    share buyback, dividend raise
  movers     "shares are trading higher" style market-mover headlines
  bad        misses, guidance cut, downgrade, offering (dilution), probe, lawsuit, recall,
             bankruptcy, delisting, CEO exit, "shares trading lower"
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

_W = r"(?:^|[^a-z])"   # word start

POSITIVE = {
    "earnings": [
        r"\bbeats?\b", r"\btops? (?:estimates|expectations|views?|forecasts?)", r"above (?:estimates|expectations|consensus)",
        r"better[- ]than[- ]expected", r"record (?:revenue|sales|quarter|profit|earnings)",
        r"raises? (?:\w+ )?(?:guidance|outlook|forecast)", r"boosts? (?:\w+ )?(?:guidance|outlook|forecast)",
        r"lifts? (?:\w+ )?(?:guidance|outlook|forecast)", r"hikes? (?:\w+ )?(?:guidance|outlook|forecast)",
        r"strong (?:results|quarter|earnings|guidance|demand)", r"surpass(?:es|ed)? (?:estimates|expectations)",
    ],
    "analyst": [
        # an analyst rating change, not a product "upgrade": "Goldman Upgrades Intel to Buy"
        r"\b(?:upgrades?|upgraded)\b.{0,60}\b(?:to|at)\s+(?:buy|strong buy|outperform|overweight|positive|accumulate|add|neutral|hold|equal[- ]weight|market perform|sector perform|peer perform|in[- ]line)\b", r"\banalyst upgrade", r"\bupgraded (?:to|by)\b",
        r"raises? (?:\w+ )?price target", r"boosts? (?:\w+ )?price target",
        r"lifts? (?:\w+ )?price target", r"(?:initiates?|starts?|resumes?) (?:coverage )?.{0,40}\b(?:buy|outperform|overweight)\b",
        r"\bto (?:buy|outperform|overweight)\b", r"top pick",
    ],
    "deal": [
        r"to be acquired", r"agrees? to be (?:acquired|bought)", r"acquired by", r"\bbuyout\b", r"takeover (?:offer|bid|approach)",
        r"receives? .{0,40}(?:offer|bid|proposal)", r"go(?:es|ing)? private", r"merger agreement",
        r"(?:wins?|awarded|secures?|lands?) .{0,40}contract", r"\bcontract (?:award|win)\b",
        r"(?:receives?|wins?|secures?|lands?|books?) .{0,40}(?:million|billion)[- ]dollar orders?",
        r"strategic partnership", r"partner(?:s|ship)? with (?:nvidia|microsoft|amazon|google|apple|meta|openai)",
    ],
    "approval": [
        r"\bfda (?:approv|clear|grant)", r"(?:receives?|wins?|gains?|secures?) .{0,30}approval",
        r"\b(?:fda|ema|regulators?|european commission|health canada|nmpa|pmda)\b.{0,25}\bapprov",
        r"breakthrough (?:therapy|device) designation", r"positive (?:topline|phase|trial|data|results)",
        r"met (?:its |the )?primary endpoint",
    ],
    "buyback": [
        r"\bbuyback\b", r"(?:share|stock) repurchase", r"repurchase program",
        r"raises? (?:quarterly )?dividend", r"(?:increases?|boosts?|hikes?) (?:quarterly )?dividend", r"special dividend",
    ],
    "movers": [
        r"(?:stock|shares?)(?: are| is)? (?:trading|moving) higher", r"\btrading higher\b", r"\b(?:jumps?|soars?|surges?|spikes?|rall(?:y|ies)|rockets?|skyrockets?)\b",
        r"\bshares? (?:rise|climb|gain)", r"\bhits? (?:new |all[- ]time |52[- ]week )high",
    ],
}

NEGATIVE = [
    r"\bmiss(?:es|ed)?\b", r"below (?:estimates|expectations|consensus)", r"worse[- ]than[- ]expected",
    r"(?:cuts?|lowers?|slashes?|reduces?|trims?) (?:\w+ )?(?:guidance|outlook|forecast)", r"guidance cut",
    r"\b(?:downgrades?|downgraded)\b.{0,60}\b(?:to|at)\s+(?:sell|strong sell|underperform|underweight|negative|reduce|neutral|hold|equal[- ]weight|market perform|sector perform|peer perform|in[- ]line)\b", r"\banalyst downgrade", r"\bdowngraded (?:to|by)\b",
    r"(?:cuts?|lowers?|slashes?) (?:\w+ )?price target",
    r"\bto (?:sell|underperform|underweight)\b",
    r"(?:public |secondary |stock |share |equity )offering", r"prices? .{0,30}offering", r"\bdilution\b", r"at[- ]the[- ]market",
    r"\b(?:probe|investigation|subpoena|lawsuit|sued|class action|fraud|indict)", r"\bsec (?:charges|investigat|probe)",
    r"\brecall(?:s|ed)?\b", r"\bbankruptcy\b", r"chapter 11", r"\bdelist", r"going concern", r"\bdefault",
    r"(?:ceo|cfo|chief executive) (?:resigns?|steps? down|exits?|departs?|ousted|fired)",
    r"(?:stock|shares?)(?: are| is)? (?:trading|moving) lower", r"\btrading lower\b", r"\b(?:plunges?|tumbles?|sinks?|slumps?|plummets?|craters?|crash(?:es)?)\b",
    r"\bshares? (?:fall|drop|slide|decline)", r"\bhalt(?:s|ed)?\b", r"\bwarns?\b", r"\blayoffs?\b", r"\bcuts? (?:\d+ )?jobs\b",
    r"(?:fda )?(?:rejects?|complete response letter|crl)\b", r"fails? .{0,20}(?:trial|endpoint)", r"\bsuspends?\b",
]

_POS = {k: [re.compile(p, re.I) for p in v] for k, v in POSITIVE.items()}
_NEG = [re.compile(p, re.I) for p in NEGATIVE]
# Headlines about many stocks at once (market wraps, lists) say little about any one stock.
_ROUNDUP = re.compile(r"(?:stocks? (?:moving|to watch)|top (?:gainers|losers|movers)|mid-day|pre-market movers|"
                      r"earnings (?:scheduled|preview)|what's going on|\d+ stocks|market (?:wrap|update)|options activity|"
                      r"whale|unusual option|these \w+ stocks)", re.I)


@dataclass
class Read:
    """What one article says about its stock."""
    kinds: set = field(default_factory=set)   # positive event types found
    bad: list = field(default_factory=list)    # negative phrases found
    score: int = 0                             # positive types minus negative phrases

    @property
    def good(self) -> bool:
        return self.score > 0 and not self.bad


def classify(headline: str, summary: str = "") -> Read:
    text = f"{headline or ''}. {summary or ''}"
    r = Read()
    hits = 0
    for kind, pats in _POS.items():
        n = sum(1 for p in pats if p.search(text))
        if n:
            r.kinds.add(kind)
            hits += min(n, 2)          # e.g. "beat estimates, raises guidance" = 2
    spans = []
    for p in _NEG:
        m = p.search(text)
        if m and not any(m.start() < e and s < m.end() for s, e in spans):   # overlapping = one phrase
            spans.append((m.start(), m.end()))
            r.bad.append(m.group(0).strip())
    r.score = hits - len(r.bad)
    return r


@dataclass
class Article:
    id: str
    headline: str
    summary: str
    symbols: list
    created: datetime
    source: str
    read: Read

    def age_min(self, now: datetime | None = None) -> float:
        now = now or datetime.now(timezone.utc)
        return (now - self.created).total_seconds() / 60

    def short(self) -> str:
        h = self.headline if len(self.headline) <= 140 else self.headline[:137] + "..."
        return f"\"{h}\" ({self.source}, {self.created:%H:%M} UTC)"

    def explain(self) -> str:
        parts = []
        if self.read.kinds:
            parts.append("good news: " + ", ".join(sorted(self.read.kinds)))
        if self.read.bad:
            parts.append("bad news: " + ", ".join(self.read.bad[:3]))
        return "; ".join(parts) or "no clear event"


def _get(item, key):
    return item.get(key) if isinstance(item, dict) else getattr(item, key, None)


def _when(v) -> datetime:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def fetch(api_key: str, secret: str, minutes: int = 30, symbols: list | None = None, pages: int = 3) -> list[Article]:
    """Articles published in the last `minutes` (newest first), classified."""
    from alpaca.data.historical.news import NewsClient
    from alpaca.data.requests import NewsRequest
    client = NewsClient(api_key, secret, raw_data=True)
    end = datetime.now(timezone.utc)
    out, token = [], None
    for _ in range(pages):
        # limit=None: alpaca-py follows the pages itself (with a number it stops there - it used
        # to return only the newest 50 stories)
        req = dict(start=end - timedelta(minutes=minutes), end=end, sort="desc", limit=None)
        if symbols:
            req["symbols"] = ",".join(symbols)
        if token:
            req["page_token"] = token
        raw = client.get_news(NewsRequest(**req))
        items = raw.get("news", []) if isinstance(raw, dict) else raw
        token = raw.get("next_page_token") if isinstance(raw, dict) else None
        for it in items or []:
            headline, summary = _get(it, "headline") or "", _get(it, "summary") or ""
            out.append(Article(str(_get(it, "id")), headline, summary, list(_get(it, "symbols") or []),
                               _when(_get(it, "created_at")), _get(it, "source") or "", classify(headline, summary)))
        if not token:
            break
    return out


def about_one_stock(a: Article, max_symbols: int = 3) -> bool:
    """True when the article is about a few specific stocks, not a market roundup."""
    return 0 < len(a.symbols) <= max_symbols and not _ROUNDUP.search(a.headline)


# The feed sometimes tags a US ticker on a foreign company with a similar name
# ("Polenergia" -> PEP, "Erste Group" -> EBS). Only trade when the headline names the company.
_NAME_JUNK = re.compile(r"\b(?:the|inc|corp|corporation|co|company|companies|ltd|limited|plc|holdings?|group|"
                        r"class [a-z]|common stock|ordinary shares|ads|adr|american depositary shares?|n\.?v|s\.?a|"
                        r"a/s|ag|se|lp|trust|incorporated)\b\.?", re.I)


def names_company(headline: str, symbol: str, company_name: str) -> bool:
    """True when the headline names the tagged company (its first name word) or its ticker."""
    if re.search(rf"\b{re.escape(symbol)}\b", headline):
        return True
    words = [w for w in re.split(r"[^A-Za-z0-9&']+", _NAME_JUNK.sub(" ", company_name or "")) if len(w) >= 3]
    return bool(words) and re.search(rf"\b{re.escape(words[0])}", headline, re.I) is not None
