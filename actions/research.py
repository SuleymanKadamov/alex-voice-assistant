"""Basic research pipeline using DuckDuckGo HTML discovery and page fetches.

Stages: query -> HTML SERP discovery (DuckDuckGo) -> fetch candidate pages -> extract article text -> synthesize summary

This implementation favors DuckDuckGo HTML search for discovery (no API key required)
and falls back to Instant Answer RelatedTopics when needed.
"""
from __future__ import annotations

import requests
import re
from core.tool_outcome import outcome_success, outcome_failure
from typing import List, Dict, Any
import time
from urllib.parse import urlparse, parse_qs, unquote
from html import unescape


_BROWSER_HEADERS = {
    'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                   '(KHTML, like Gecko) Chrome/130.0 Safari/537.36'),
    'Accept-Language': 'tr-TR,tr;q=0.9,en;q=0.8',
}


def _duckduckgo_instant(query: str) -> Dict[str, Any]:
    try:
        resp = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
            timeout=8,
            headers={"User-Agent": "ALEX-research/1.0"},
        )
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        return {"error": str(e)}


def _discover_duckduckgo_html(query: str, max_results: int = 10) -> List[Dict[str, Any]]:
    """Use DuckDuckGo HTML search to extract organic result links.

    Returns a list of candidates with fields: title, url, provider, rank
    """
    try:
        resp = requests.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query},
            headers=_BROWSER_HEADERS,
            timeout=8,
        )
        resp.raise_for_status()
        html = resp.text
    except Exception:
        return []

    # strip scripts/styles
    html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", html)

    anchors = re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, flags=re.I | re.S)
    results: List[Dict[str, Any]] = []
    seen = set()
    rank = 0
    for href, inner in anchors:
        href = unescape(href.strip())
        if not href or href.startswith("javascript:") or href.startswith('#'):
            continue
        # unwrap ddg redirect wrapper
        if href.startswith('/l/?') or 'uddg=' in href:
            parsed = urlparse(href)
            qs = parse_qs(parsed.query)
            uddg = qs.get('uddg')
            if uddg:
                href = unquote(uddg[0])
        p = urlparse(href)
        if not p.scheme or not p.netloc:
            continue
        domain = p.netloc.lower()
        if 'duckduckgo.com' in domain:
            continue

        title = re.sub(r'<[^>]+>', '', inner or '')
        title = unescape(title).strip() or href

        key = (p.netloc + p.path).lower()
        if key in seen:
            continue
        seen.add(key)
        rank += 1
        results.append({'title': title, 'url': href, 'provider': 'duckduckgo_html', 'rank': rank})
        if len(results) >= max_results:
            break

    return results


def _decode_bing_href(href: str) -> str:
    """Bing sometimes wraps results as bing.com/ck/a?...&u=a1<base64url(url)>."""
    if "bing.com/ck/a" not in href:
        return href
    try:
        import base64
        u = parse_qs(urlparse(href).query).get("u", [""])[0]
        if u.startswith("a1"):
            u = u[2:]
        u += "=" * (-len(u) % 4)
        return base64.urlsafe_b64decode(u.encode()).decode("utf-8", "ignore")
    except Exception:
        return href


def _discover_bing(query: str, max_results: int = 10) -> List[Dict[str, Any]]:
    try:
        resp = requests.get(
            "https://www.bing.com/search",
            params={"q": query, "setlang": "tr", "cc": "TR"},
            headers=_BROWSER_HEADERS,
            timeout=8,
        )
        resp.raise_for_status()
        html = resp.text
    except Exception:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for block in re.findall(r'(?is)<li class="b_algo".*?</li>', html):
        m = re.search(r'(?is)<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block)
        if not m:
            continue
        href = _decode_bing_href(unescape(m.group(1)))
        p = urlparse(href)
        if not p.scheme.startswith("http") or "bing.com" in p.netloc:
            continue
        key = (p.netloc + p.path).lower()
        if key in seen:
            continue
        seen.add(key)
        title = unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip() or href
        results.append({"title": title, "url": href, "provider": "bing", "rank": len(results) + 1})
        if len(results) >= max_results:
            break
    return results


def _discover_wikipedia(query: str, max_results: int = 3) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for lang in ("tr", "en"):
        try:
            resp = requests.get(
                f"https://{lang}.wikipedia.org/w/api.php",
                params={"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": max_results},
                headers={"User-Agent": "ALEX-assistant/1.0 (personal use)"},
                timeout=8,
            )
            resp.raise_for_status()
            for hit in (resp.json().get("query") or {}).get("search", []):
                title = hit.get("title", "")
                if title:
                    results.append({
                        "title": f"Wikipedia: {title}",
                        "url": f"https://{lang}.wikipedia.org/wiki/{title.replace(' ', '_')}",
                        "provider": f"wikipedia_{lang}",
                        "rank": len(results) + 1,
                    })
        except Exception:
            continue
        if results:
            break
    return results[:max_results]


_JUNK_MARKERS = (
    "©", "copyright", "tüm hakları", "kullanım koşulları", "gizlilik", "çerez", "cookie",
    "giriş yap", "üye ol", "login", "abone ol", "bildirimler", "uygulamayı indir", "şimdi dene",
)


def _extract_text_from_html(html: str, max_chars: int = 3000) -> str:
    """Readable text from a page: paragraphs, headings, list items and table rows.

    Navigation, menus, headers and footers are dropped (they used to fill the
    summary with "Giriş Yap | Kullanım Koşulları" junk). Table rows are kept
    because prices / numbers usually live in tables.
    """
    doc = re.sub(r'(?is)<(script|style|noscript|svg|nav|header|footer|aside|form|button|select)[^>]*>.*?</\1>', ' ', html)
    doc = re.sub(r'(?is)<!--.*?-->', ' ', doc)
    main = re.search(r'(?is)<(article|main)[^>]*>(.*?)</\1>', doc)
    scope = main.group(2) if main and len(main.group(2)) > 500 else doc

    blocks = re.findall(r'(?is)<(p|h1|h2|h3|li|tr|td)[^>]*>(.*?)</\1>', scope)
    clean: list = []
    seen = set()
    total = 0
    for tag, inner in blocks:
        inner = re.sub(r'(?is)</t[dh]>\s*<t[dh][^>]*>', ' | ', inner)  # keep table columns apart
        txt = unescape(re.sub(r'<[^>]+>', ' ', inner))
        txt = re.sub(r'\s+', ' ', txt).strip(' |')
        if not txt or txt in seen:
            continue
        tag = tag.lower()
        has_digit = any(ch.isdigit() for ch in txt)
        # short menu-like fragments are noise unless they carry numbers (prices, dates)
        if tag in {"p", "li"} and len(txt) < 40 and not has_digit:
            continue
        if tag in {"tr", "td"} and not has_digit:
            continue
        if tag in {"h1", "h2", "h3"} and len(txt) < 15:
            continue
        low = txt.casefold()
        if any(j in low for j in _JUNK_MARKERS):
            continue
        seen.add(txt)
        clean.append(txt)
        total += len(txt)
        if total > max_chars:
            break
    return '\n'.join(clean)[:max_chars]


def web_research(query: str, max_sources: int = 3) -> Dict[str, Any]:
    if not query or not str(query).strip():
        return outcome_failure('Empty query', {})
    t0 = time.time()
    sources_attempted = []
    sources_successful = []
    snippets = []

    # Discovery chain: DuckDuckGo HTML -> Bing -> Wikipedia.
    # (DuckDuckGo often blocks automated requests and returns 0 results.)
    providers_tried = []
    discovered = _discover_duckduckgo_html(query, max_results=max_sources * 3)
    providers_tried.append(f"duckduckgo_html:{len(discovered)}")
    if len(discovered) < max_sources:
        bing = _discover_bing(query, max_results=max_sources * 3)
        providers_tried.append(f"bing:{len(bing)}")
        discovered += bing
    q_low = query.casefold()
    definitional = any(w in q_low for w in ("nedir", "kimdir", "ne demek", "hakkında", "what is", "who is"))
    if definitional:
        # "X nedir" -> an encyclopedia page beats product/marketing pages.
        clean_q = re.sub(r"\b(nedir|kimdir|ne demek|hakkında|what is|who is)\b", "", q_low).strip() or query
        wiki_first = _discover_wikipedia(clean_q, max_results=1)
        providers_tried.append(f"wikipedia_first:{len(wiki_first)}")
        discovered = wiki_first + discovered
    if len(discovered) < max_sources:
        wiki = _discover_wikipedia(query, max_results=max_sources)
        providers_tried.append(f"wikipedia:{len(wiki)}")
        discovered += wiki
    # Wikipedia pages are good background, but put real web results first.

    # Filter and dedupe candidates
    candidates: List[Dict[str, Any]] = []
    seen_urls = set()
    for d in discovered:
        url = d.get('url')
        if not url:
            continue
        if url.startswith('javascript:') or url.startswith('mailto:'):
            continue
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            continue
        key = (parsed.netloc + parsed.path).lower()
        if key in seen_urls:
            continue
        seen_urls.add(key)
        candidates.append(d)

    # Attempt to fetch up to max_sources successful pages
    for cand in candidates[: max_sources * 3]:
        url = cand.get('url')
        sources_attempted.append(url)
        try:
            r = requests.get(url, timeout=8, headers=_BROWSER_HEADERS, allow_redirects=True)
            r.raise_for_status()
            content_type = r.headers.get('Content-Type', '')
            if 'text/html' not in content_type:
                continue
            text = _extract_text_from_html(r.text)
            title = ''
            m = re.search(r'<title[^>]*>(.*?)</title>', r.text, flags=re.I | re.S)
            if m:
                title = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', m.group(1))).strip()
            if text and len(text) > 200:
                sources_successful.append({'title': title or cand.get('title'), 'url': url})
                snippets.append(text)
        except Exception:
            continue
        if len(sources_successful) >= max_sources:
            break

    status = 'FAIL'
    if snippets:
        status = 'PASS' if len(sources_successful) >= 1 else 'PARTIAL'

    evidence = {
        'query': query,
        'search_provider': ','.join(providers_tried),
        'sources_discovered': [ { 'title': d.get('title'), 'url': d.get('url'), 'provider': d.get('provider'), 'rank': d.get('rank') } for d in discovered ],
        'sources_attempted': sources_attempted,
        'sources_successful': sources_successful,
        'elapsed_seconds': round(time.time() - t0, 2),
    }

    if snippets:
        # Her kaynaktan eşit pay al: eskiden ilk 1500 karakter = neredeyse tek kaynak.
        per = max(600, 4200 // max(1, len(snippets)))
        summary = '\n\n'.join(
            f"[Kaynak {i + 1}: {src.get('title') or src.get('url')}]\n{txt[:per]}"
            for i, (src, txt) in enumerate(zip(sources_successful, snippets))
        )
        kaynaklar = ", ".join((s.get('title') or s.get('url') or '') for s in sources_successful)
        # ÖNEMLİ: Özetin KENDİSİ sonuç olarak dönüyor ki ALEX bunu okuyup
        # kullanıcıya cevap verebilsin. ("Research completed" diye boş dönmesin.)
        result_text = (
            f"İnternetten {len(sources_successful)} kaynaktan derlediğim bilgiler "
            f"(bunları kendi cümlelerinle özetleyip kullanıcıya söyle; kaynak: {kaynaklar}):\n\n{summary}"
        )
        return outcome_success(result_text, {**evidence, 'summary': summary, 'status': status}, verified=True)
    return outcome_failure(
        'İnternetten içerik çekemedim (arama motoru engellemiş olabilir). '
        'Konu güncel bir bilgi değilse kendi bilginle cevap ver; güncel bir şeyse '
        'kullanıcıya ulaşamadığını söyle.',
        evidence, result=status)
