#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
수령액노트 — 2027 프리랜서 원천징수 3.3% → 2.2% 계산기 (withholding-2027) 로컬 검증

실행 (프로젝트 루트 기준):
    python3 tests/verify_app.py

검증 항목
  1) 정적 검사 — 메타(canonical·og:url·google-site-verification·robots) · GoatCounter 1회 ·
     placeholder(광고 자리·TODO) 0건 · 외부 리소스 0건 · 고지문/출처표/대가성 문구 ·
     robots.txt · sitemap.xml · localStorage 키 유지 · 8개 업종 · 쿠팡 슬롯 hidden
  2) 계산 정확성 — 3.3% vs 2.2% 원천징수·실수령액·역산(이진 탐색)·연간 환급 추정을
     파이썬 독립 레퍼런스 구현과 대조 (수치는 2026-12-26 초안 검증값 그대로)
  3) Playwright — 탭 전환 · localStorage 저장/복원 · 복사 버튼 · 반응형(1280·390·320)
     가로 넘침 0 · 콘솔/페이지 오류 0 · 실패 요청 0 · 외부 요청 GoatCounter 외 0 ·
     스크린샷 tests/preview_desktop.png · tests/preview_mobile.png
"""
import functools
import io
import json
import math
import os
import re
import socket
import threading
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPORT_PATH = os.path.join(HERE, "report.json")
URL = "https://koreansumilim.github.io/withholding-2027/"
VERIFY_CODE = "mgAqCzNkf-Hafx-MFRhesnmiX5JUXHTx2pTtI01GIb0"
GC_SRC = "//gc.zgo.at/count.js"
GC_DATA = "https://koreansumilim.goatcounter.com/count"
STORAGE_KEY = "kj_withholding_2027_v1"
DISCLOSURE = "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
COUPANG_URL = "https://link.coupang.com/a/jRMtNC8yhU?subid=webtool"
DISCLAIMER = "참고용 간이 추정이며 세무·법률 자문이 아닙니다."

BUNDLED_LIBS = "/workspace/.local/chromium-deps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(BUNDLED_LIBS):
    cur = os.environ.get("LD_LIBRARY_PATH", "")
    if BUNDLED_LIBS not in cur:
        os.environ["LD_LIBRARY_PATH"] = BUNDLED_LIBS + (":" + cur if cur else "")

from playwright.sync_api import sync_playwright  # noqa: E402

results = []
metrics = {}


def check(cid, name, cond, detail=""):
    ok = bool(cond)
    results.append({"id": cid, "name": name, "ok": ok, "detail": str(detail)[:500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {cid} — {name}" + (f" :: {detail}" if detail else ""))
    return ok


# ============================================================================
# 파이썬 독립 레퍼런스 구현 — 초안 JS 엔진과 같은 정의를 독립적으로 다시 쓴 것
# ============================================================================
RATES = {"2026": 0.03, "2027": 0.02}
BIZ = {
    "940909": (0.641, 0.497), "940926": (0.644, 0.502), "940100": (0.587, 0.422),
    "940600": (0.584, 0.418), "940903": (0.617, 0.464), "940906": (0.776, 0.686),
    "940913": (0.737, 0.632), "940918": (0.794, 0.712),
}
BRACKETS = [
    (14000000, 0.06, 0), (50000000, 0.15, 1260000), (88000000, 0.24, 5760000),
    (150000000, 0.35, 15440000), (300000000, 0.38, 19940000), (500000000, 0.40, 25940000),
    (1000000000, 0.42, 35940000), (float("inf"), 0.45, 65940000),
]


def trunc10(n):
    return n // 10 * 10


def ref_withhold(amount, when):
    income_tax = trunc10(math.floor(amount * RATES[when]))
    local_tax = trunc10(math.floor(income_tax * 0.1))
    return {"incomeTax": income_tax, "localTax": local_tax,
            "total": income_tax + local_tax, "net": amount - income_tax - local_tax}


def ref_reverse(target, when):
    lo, hi = 0, math.ceil(target / 0.9) + 100
    while lo < hi:
        mid = (lo + hi) // 2
        if ref_withhold(mid, when)["net"] >= target:
            hi = mid
        else:
            lo = mid + 1
    return lo


def ref_refund(income, year, biz, dependents=1, deduct=0):
    b, e = BIZ[biz]
    expense = round(min(income, 40000000) * b + max(0, income - 40000000) * e)
    biz_income = max(0, income - expense)
    tax_base = max(0, biz_income - 1500000 * dependents - deduct)
    rate, cut = next((r, c) for up, r, c in BRACKETS if tax_base <= up)
    calc_tax = max(0, math.floor(tax_base * rate - cut)) if tax_base > 0 else 0
    std_credit = min(70000, calc_tax) if calc_tax > 0 else 0
    determined = max(0, calc_tax - std_credit)
    local = trunc10(math.floor(determined * 0.1))
    total_tax = determined + local
    prepaid = ref_withhold(income, year)["total"]
    return {"expense": expense, "bizIncome": biz_income, "taxBase": tax_base, "calcTax": calc_tax,
            "determined": determined, "local": local, "totalTax": total_tax,
            "prepaid": prepaid, "diff": prepaid - total_tax}


# ============================================================================
# 로컬 HTTP 서버
# ============================================================================
class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_server():
    port = free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), functools.partial(QuietHandler, directory=ROOT))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{port}"


class Tracker:
    def __init__(self, base):
        self.base = base
        self.console_errors = []
        self.page_errors = []
        self.failed_requests = []
        self.external_requests = []
        self.gc_requests = []
        self.requests = []

    def attach(self, page, label=""):
        page.on("console", lambda m: self.console_errors.append(f"{label}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: self.page_errors.append(f"{label}: {e}"))
        page.on("requestfailed", lambda r: None if ("goatcounter" in r.url or "gc.zgo.at" in r.url)
                else self.failed_requests.append(f"{label}: {r.url}"))

        def on_req(r):
            url = r.url
            self.requests.append(url)
            if "goatcounter" in url or "gc.zgo.at" in url:
                self.gc_requests.append(f"{label}: {url}")
                return
            if not (url.startswith(self.base) or url.startswith("data:") or url.startswith("blob:")):
                self.external_requests.append(f"{label}: {url}")
        page.on("request", on_req)


def txt(pg, sel):
    return pg.inner_text(sel).replace("\n", "").replace(" ", "").strip()


def run():
    httpd, base = start_server()
    tracker = Tracker(base)
    try:
        # ================= 정적 검사 =================
        with io.open(os.path.join(ROOT, "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        with urllib.request.urlopen(base + "/index.html", timeout=10) as r:
            check("http_index", "로컬 index.html HTTP 200", r.status == 200 and len(html) > 30000, len(html))

        check("title", "title: 2027 프리랜서 원천징수 3.3% → 2.2% 계산기 … 수령액노트",
              "<title>2027 프리랜서 원천징수 3.3% → 2.2% 계산기 | 실수령액·역산·5월 환급 — 수령액노트</title>" in html)
        check("meta_desc_kw", "description·keywords에 핵심 키워드(3.3% 계산기·2.2% 원천징수·단순경비율·940909)",
              all(k in html for k in ["3.3% 계산기", "2.2% 원천징수", "2027 원천징수", "단순경비율", "940909"]))
        check("canonical", "canonical = 배포 URL (1개)", html.count('rel="canonical"') == 1
              and f'<link rel="canonical" href="{URL}">' in html)
        check("og_url", "og:url = 배포 URL", f'<meta property="og:url" content="{URL}">' in html)
        check("og_title_desc", "og:title·og:description·og:site_name·twitter 카드 존재",
              'property="og:title"' in html and 'property="og:description"' in html
              and 'property="og:site_name" content="수령액노트"' in html and 'name="twitter:card"' in html)
        check("google_verify", "google-site-verification 메타 = GSC 실제 값",
              html.count('name="google-site-verification"') == 1
              and f'content="{VERIFY_CODE}"' in html)
        check("robots_meta", "robots index,follow · lang=ko", '<meta name="robots" content="index, follow">' in html
              and '<html lang="ko">' in html)
        check("goatcounter_once", "GoatCounter 표준 태그 1회 (koreansumilim) · </body> 직전",
              html.count("data-goatcounter=") == 1
              and f'<script data-goatcounter="{GC_DATA}" async src="{GC_SRC}"></script>\n</body>' in html)
        check("no_placeholders", "placeholder 문구 0건 (광고 자리·TODO·상품 카드 자리·XXXXXX)",
              all(x not in html for x in ["광고 자리", "TODO", "상품 카드 자리", "XXXXXX", "seoullocallab.goatcounter"]))
        html_no_gc = html.replace(f'<script data-goatcounter="{GC_DATA}" async src="{GC_SRC}"></script>', '')
        html_no_gc = html_no_gc.replace(f'<link rel="canonical" href="{URL}">', '')
        check("no_external_resources", "외부 CSS/JS/폰트/이미지 요청 0 (GoatCounter 예외)",
              not re.search(r'<(?:link|script|img)[^>]+(?:href|src)="(?:https?:)?//', html_no_gc)
              and "fonts.googleapis" not in html and "cdn." not in html)
        allowed_ai_cta = 'href="https://koreansumilim.github.io/ai-income-finder/"'
        allowed_coupang = f'href="{COUPANG_URL}"'
        check("no_anchor_links", "본문 외부 링크(a href=http) — AI 진단기 배너 1개 + 쿠팡 슬롯 1개만",
              not re.search(r'<a [^>]*href="http', html.replace(allowed_ai_cta, '').replace(allowed_coupang, '')))
        check("ai_income_banner", "AI 부수익 진단기 배너 + GoatCounter 클릭 이벤트(cta:ai-income-finder-from-withholding-2027)",
              'id="ai-kit-banner"' in html
              and 'data-goatcounter-click="cta:ai-income-finder-from-withholding-2027"' in html
              and 'href="https://koreansumilim.github.io/ai-income-finder/"' in html
              and 'target="_blank" rel="noopener"' in html)
        check("adsense_removed", "AdSense placeholder 슬롯·data-ad-slot 0건", "data-ad-slot" not in html and "AdSense" not in html)
        check("coupang_slot_active", "쿠팡 파트너스 슬롯 활성: ?subid=webtool 링크 · rel(noopener sponsored) · GoatCounter 클릭 ID",
              'data-aff-slot="coupang-1" aria-label="쿠팡 파트너스 추천 상품">' in html
              and f'href="{COUPANG_URL}"' in html
              and 'target="_blank" rel="noopener sponsored" data-goatcounter-click="coupang:withholding-2027-bottom"' in html)
        check("disclosure_kept", "쿠팡 파트너스 공식 대가성 문구 유지", DISCLOSURE in html and html.count(DISCLOSURE) == 1)
        check("disclaimer", "고지문 유지(참고용 간이 추정·세무 자문 아님)", DISCLAIMER in html
              and "국세청 홈택스 모의계산 또는 세무사에게 확인하세요" in html)
        check("sources_table", "출처표: 소득세법 §129①3·지방세법 §103조의13·2026.12.22 공포·고시 제2026-14호·2025년 귀속",
              all(k in html for k in ["소득세법 §129①3", "지방세법 §103조의13", "2026.12.22 공포", "고시 제2026-14호", "2025년 귀속"]))
        check("biz_8", "단순경비율 8개 업종 코드 상수 유지", all(c in html for c in BIZ.keys())
              and "2027년 3월에 2027년 귀속 경비율이 고시됩니다" in html)
        check("storage_key", "localStorage 키 kj_withholding_2027_v1 유지", f"var KEY = '{STORAGE_KEY}';" in html)
        check("a11y_roles", "탭 role=tab 3개 · 결과 aria-live",
              html.count('role="tab"') == 3 and html.count('aria-live="polite"') >= 3)

        with urllib.request.urlopen(base + "/robots.txt", timeout=10) as r:
            robots = r.read().decode()
        check("robots_txt", "robots.txt: Allow / + Sitemap URL",
              "User-agent: *" in robots and "Allow: /" in robots and f"Sitemap: {URL}sitemap.xml" in robots)
        sitemap = urllib.request.urlopen(base + "/sitemap.xml", timeout=10).read().decode()
        root = ET.fromstring(sitemap)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls = root.findall("sm:url", ns)
        locs = [u.find("sm:loc", ns).text for u in urls]
        check("sitemap_xml", "sitemap.xml: URL 1개 = 배포 URL · lastmod 2026-12-26",
              locs == [URL] and "2026-12-26" in sitemap)
        check("nojekyll", ".nojekyll 존재", os.path.isfile(os.path.join(ROOT, ".nojekyll")))

        # 레퍼런스 자체 sanity (초안 검증값)
        check("ref_core", "레퍼런스: 300만 2027 → 2,934,000 · 2026 → 2,901,000 · 차이 33,000",
              ref_withhold(3000000, "2027")["net"] == 2934000 and ref_withhold(3000000, "2026")["net"] == 2901000)
        check("ref_reverse", "레퍼런스: 300만 역산 2027 → 3,067,470 · 2026 → 3,102,370",
              ref_reverse(3000000, "2027") == 3067470 and ref_reverse(3000000, "2026") == 3102370)
        check("ref_refund", "레퍼런스: 2027 귀속 3,000만·940909 → 환급 125,180 · 2026 → 455,180",
              ref_refund(30000000, "2027", "940909")["diff"] == 125180
              and ref_refund(30000000, "2026", "940909")["diff"] == 455180)

        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ===================== Mobile 390 =====================
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                                      permissions=["clipboard-read", "clipboard-write"])
            pg = ctx.new_page()
            tracker.attach(pg, "mobile")
            pg.goto(base + "/index.html", wait_until="networkidle")

            # 기본 렌더 (초안 기본값: 300만·2027)
            check("run_default_pay", "기본: 300만·2027(2.2%) → 실수령 2,934,000원",
                  txt(pg, "#pay-net") == "2,934,000원", txt(pg, "#pay-net"))
            brk = pg.inner_text("#pay-break")
            check("run_default_break", "내역: 소득세 2% 60,000 · 지방소득세 6,000 · 실수령 2,934,000",
                  "60,000원" in brk and "6,000원" in brk and "2,934,000원" in brk, brk.replace("\n", " | "))
            check("run_default_compare", "비교 문구: 2026년(3.3%) 2,901,000 → 33,000 더 받아요",
                  "2,901,000원" in pg.inner_text("#pay-compare") and "33,000원더받아요" in pg.inner_text("#pay-compare").replace(" ", ""),
                  pg.inner_text("#pay-compare"))

            pg.click('#pay-when button[data-when="2026"]')
            pg.wait_for_timeout(60)
            check("run_pay_2026", "300만·2026(3.3%) → 실수령 2,901,000원", txt(pg, "#pay-net") == "2,901,000원", txt(pg, "#pay-net"))
            check("run_pay_2026_cmp", "2026 선택 시: 2027이면 33,000 더 받아요 문구",
                  "33,000원" in pg.inner_text("#pay-compare") and "2,934,000원" in pg.inner_text("#pay-compare"),
                  pg.inner_text("#pay-compare"))
            pg.click('#pay-when button[data-when="2027"]')

            # 빠른 표 (5개 금액)
            rows = pg.eval_on_selector_all("#pay-table tbody tr", "els => els.map(e => e.innerText.replace(/\\s+/g,' ').trim())")
            exp_rows = []
            for a in (1000000, 2000000, 3000000, 5000000, 10000000):
                r27, r26 = ref_withhold(a, "2027"), ref_withhold(a, "2026")
                exp_rows.append((a, r27["incomeTax"], r27["localTax"], r27["net"], r27["net"] - r26["net"]))
            ok_rows = len(rows) == 5
            for row, (a, it, lt, net, gain) in zip(rows, exp_rows):
                digits = row.replace(",", "")
                ok_rows = ok_rows and all(str(v) in digits for v in (a, it, lt, net, gain))
            check("run_table", "지급액별 빠른 표 5행 = 레퍼런스(2.2% 기준·2026 대비 증가분)", ok_rows, rows[:2])
            check("run_table_highlight", "현재 금액(300만) 행 하이라이트", pg.locator("#pay-table tbody tr.hl").count() == 1
                  and "3000000" in pg.inner_text("#pay-table tbody tr.hl").replace(",", "").replace("원", ""))

            # 금액 입력 → 레퍼런스 대조 (3.3%·2.2% 각각)
            ok_input = True
            for amt in (1234567, 7000000, 15000000):
                pg.fill("#pay-amount", str(amt))
                pg.wait_for_timeout(30)
                for when in ("2027", "2026"):
                    pg.click(f'#pay-when button[data-when="{when}"]')
                    pg.wait_for_timeout(30)
                    want = f"{ref_withhold(amt, when)['net']:,}원"
                    if txt(pg, "#pay-net") != want:
                        ok_input = False
                        check("run_input_dbg", f"{amt} {when} 기대 {want}", False, txt(pg, "#pay-net"))
            check("run_input_ref", "임의 금액 3개 × 지급시기 2개 = 레퍼런스 실수령액과 일치", ok_input)

            # 역산 탭
            pg.click("#tab-net")
            pg.wait_for_timeout(60)
            check("run_tab_net", "탭 전환: 역산 패널 표시 · 지급분 패널 숨김",
                  pg.locator("#panel-net").is_visible() and pg.locator("#panel-pay").is_hidden()
                  and pg.get_attribute("#tab-net", "aria-selected") == "true")
            pg.fill("#net-target", "3000000")
            pg.wait_for_timeout(60)
            want_amt = ref_reverse(3000000, "2027")
            check("run_reverse_2027", f"역산 300만·2027 → 세전 {want_amt:,}원", txt(pg, "#net-amount") == f"{want_amt:,}원", txt(pg, "#net-amount"))
            net_break = pg.inner_text("#net-break")
            check("run_reverse_break", "역산 내역: 실제 입금액 3,000,000원 이상 + 소득세·지방소득세",
                  "3,000,000원" in net_break and str(ref_withhold(want_amt, "2027")["incomeTax"])[:5] in net_break.replace(",", ""))
            pg.click('#net-when button[data-when="2026"]')
            pg.wait_for_timeout(60)
            check("run_reverse_2026", f"역산 300만·2026 → 세전 {ref_reverse(3000000, '2026'):,}원",
                  txt(pg, "#net-amount") == f"{ref_reverse(3000000, '2026'):,}원", txt(pg, "#net-amount"))
            ok_rev = True
            for target in (1500000, 4321000, 8800000):
                pg.fill("#net-target", str(target))
                pg.wait_for_timeout(30)
                for when in ("2027", "2026"):
                    pg.click(f'#net-when button[data-when="{when}"]')
                    pg.wait_for_timeout(30)
                    if txt(pg, "#net-amount") != f"{ref_reverse(target, when):,}원":
                        ok_rev = False
            check("run_reverse_ref", "임의 목표 금액 3개 × 지급시기 2개 = 레퍼런스 역산과 일치", ok_rev)

            # 연간 환급 추정 탭
            pg.click("#tab-refund")
            pg.wait_for_timeout(60)
            pg.fill("#ref-income", "30000000")
            pg.wait_for_timeout(60)
            check("run_refund_2027", "환급 추정: 2027 귀속·3,000만·940909 → 환급 약 125,180원",
                  "환급약125,180원" in txt(pg, "#ref-result"), pg.inner_text("#ref-result"))
            rb = pg.inner_text("#ref-break")
            check("run_refund_break", "환급 내역: 필요경비 19,230,000 · 과세표준 9,270,000 · 결정세액 534,820 · 원천징수 660,000",
                  all(x in rb for x in ["19,230,000원", "9,270,000원", "534,820원", "660,000원"]), rb.replace("\n", " | "))
            pg.click('#ref-year button[data-year="2026"]')
            pg.wait_for_timeout(60)
            check("run_refund_2026", "환급 추정: 2026 귀속·3,000만 → 환급 약 455,180원",
                  "환급약455,180원" in txt(pg, "#ref-result"), pg.inner_text("#ref-result"))
            pg.click('#ref-year button[data-year="2027"]')
            pg.wait_for_timeout(60)

            # 업종 변경 (작가 940100)
            pg.select_option("#ref-biz", "940100")
            pg.wait_for_timeout(60)
            w100 = ref_refund(30000000, "2027", "940100")
            w100_txt = f"{abs(w100['diff']):,}"
            check("run_refund_biz", f"업종 변경(940100 작가) → 환급 {w100_txt}원",
                  w100_txt in pg.inner_text("#ref-result"), pg.inner_text("#ref-result"))
            pg.select_option("#ref-biz", "940909")

            # 부양가족 2명 + 추가 공제 100만
            pg.fill("#ref-dependents", "2")
            pg.fill("#ref-deduct", "1000000")
            pg.wait_for_timeout(60)
            wdep = ref_refund(30000000, "2027", "940909", 2, 1000000)
            check("run_refund_dep_ded", f"부양가족 2명·추가공제 100만 → 환급 {wdep['diff']:,}원",
                  f"{wdep['diff']:,}" in pg.inner_text("#ref-result"), pg.inner_text("#ref-result"))
            pg.fill("#ref-dependents", "1")
            pg.fill("#ref-deduct", "0")
            pg.wait_for_timeout(30)

            # 추가 납부 케이스 (5,000만·940926)
            pg.fill("#ref-income", "50000000")
            pg.select_option("#ref-biz", "940926")
            pg.wait_for_timeout(60)
            w50 = ref_refund(50000000, "2027", "940926")
            check("run_refund_negative", "5,000만·940926 → 추가 납부 약 360,800원 표시",
                  w50["diff"] < 0 and "추가납부약360,800원" in txt(pg, "#ref-result"), pg.inner_text("#ref-result"))
            pg.select_option("#ref-biz", "940909")

            # 경계: 7,500만 이상 · 단순경비율 미해당
            pg.fill("#ref-income", "75000000")
            pg.wait_for_timeout(60)
            check("run_refund_over75", "7,500만 이상 → '세무 상담 필요' 안내", "세무상담" in txt(pg, "#ref-result"), pg.inner_text("#ref-result"))
            pg.fill("#ref-income", "30000000")
            pg.click('#ref-simple button[data-simple="no"]')
            pg.wait_for_timeout(60)
            check("run_refund_nosimple", "단순경비율 미해당 → '세무 상담 필요' 안내", "세무상담" in txt(pg, "#ref-result"))
            pg.click('#ref-simple button[data-simple="yes"]')
            pg.wait_for_timeout(60)

            yc = pg.inner_text("#year-compare")
            check("run_year_compare", "2027 안내 카드: 2026 990,000 → 2027 660,000 → 매달 통장에 +330,000",
                  "990,000원" in yc and "660,000원" in yc and "330,000원" in yc, yc.replace("\n", " | "))

            # localStorage 저장/복원
            pg.click("#tab-pay")
            pg.click('#pay-when button[data-when="2027"]')
            pg.fill("#pay-amount", "4321000")
            pg.wait_for_timeout(60)
            saved = pg.evaluate(f"JSON.parse(localStorage.getItem('{STORAGE_KEY}'))")
            check("run_storage_saved", "localStorage 저장: payAmount 4321000 · tab pay · refBiz 940909",
                  saved and saved.get("payAmount") == 4321000 and saved.get("tab") == "pay"
                  and saved.get("refBiz") == "940909" and saved.get("refIncome") == 30000000, saved)
            pg.reload(wait_until="networkidle")
            pg.wait_for_timeout(80)
            check("run_storage_restore", "새로고침 후 복원: 432만·2027 → 실수령 레퍼런스 일치",
                  pg.input_value("#pay-amount") == "4321000"
                  and txt(pg, "#pay-net") == f"{ref_withhold(4321000, '2027')['net']:,}원", txt(pg, "#pay-net"))

            # 복사 버튼
            pg.click("#pay-copy")
            pg.wait_for_timeout(120)
            clip = pg.evaluate("navigator.clipboard.readText()")
            check("run_copy", "결과 복사: 클립보드에 지급액·원천징수·실수령액·#수령액노트",
                  "원천징수 2.2%" in clip and "4,321,000원" in clip and f"{ref_withhold(4321000, '2027')['net']:,}원" in clip and "#수령액노트" in clip, clip[:120])
            check("run_toast", "복사 후 토스트 표시", pg.locator("#toast.show").count() == 1)

            # 레이아웃: 모바일 가로 넘침 0 · 쿠팡 슬롯 미노출 · 광고 placeholder 미노출
            sw = pg.evaluate("document.documentElement.scrollWidth"); iw = pg.evaluate("window.innerWidth")
            check("run_mobile_hscroll", "모바일 390 가로 스크롤 0", sw <= iw, f"{sw}/{iw}")
            check("run_coupang_slot_ui", "쿠팡 슬롯 화면에 노출 · ?subid=webtool 링크 · 대가성 문구",
                  pg.locator('[data-aff-slot="coupang-1"]').is_visible()
                  and pg.locator('[data-aff-slot="coupang-1"] a.aff-card').get_attribute("href") == COUPANG_URL
                  and pg.locator('[data-aff-slot="coupang-1"] a.aff-card').get_attribute("data-goatcounter-click") == "coupang:withholding-2027-bottom"
                  and DISCLOSURE in pg.inner_text('[data-aff-slot="coupang-1"]'))
            check("run_no_ad_visible", "화면에 '광고 자리'·TODO 텍스트 없음",
                  "광고 자리" not in pg.inner_text("body") and "TODO" not in pg.inner_text("body"))
            check("run_footer_visible", "푸터 고지문·기준 확인일 2026-12-26 노출",
                  "참고용 간이 추정이며 세무·법률 자문이 아닙니다" in pg.inner_text("footer")
                  and "2026-12-26" in pg.inner_text("footer"))
            check("run_faq", "FAQ 5문항(details) 존재 · 첫 항목 열림",
                  pg.locator("details").count() == 5 and pg.locator("details").first.get_attribute("open") is not None)
            check("run_gc_script_dom", "GoatCounter 스크립트 DOM 1개 · window.goatcounter 초기화",
                  pg.locator('script[data-goatcounter="https://koreansumilim.goatcounter.com/count"]').count() == 1
                  and pg.evaluate("typeof window.goatcounter === 'object' && typeof window.goatcounter.count === 'function'"))
            pg.screenshot(path=os.path.join(HERE, "preview_mobile.png"), full_page=True)

            # 320px 최소 폭
            pg.set_viewport_size({"width": 320, "height": 700})
            pg.wait_for_timeout(120)
            sw320 = pg.evaluate("document.documentElement.scrollWidth"); iw320 = pg.evaluate("window.innerWidth")
            check("run_mobile320_hscroll", "모바일 320 가로 스크롤 0", sw320 <= iw320, f"{sw320}/{iw320}")
            pg.set_viewport_size({"width": 390, "height": 844})

            ctx.close()

            # ===================== Desktop 1280 =====================
            ctx2 = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR")
            pg2 = ctx2.new_page()
            tracker.attach(pg2, "desktop")
            pg2.goto(base + "/index.html", wait_until="networkidle")
            sw = pg2.evaluate("document.documentElement.scrollWidth"); iw = pg2.evaluate("window.innerWidth")
            check("run_desktop_hscroll", "데스크톱 1280 가로 스크롤 0", sw <= iw, f"{sw}/{iw}")
            check("run_desktop_default", "데스크톱 기본값 300만·2027 → 2,934,000원", txt(pg2, "#pay-net") == "2,934,000원")
            wrap_w = pg2.evaluate("Math.round(document.querySelector('main.wrap').getBoundingClientRect().width)")
            check("run_desktop_wrap", "데스크톱 본문 폭 720px 이내 중앙 정렬", wrap_w <= 720, wrap_w)
            pg2.screenshot(path=os.path.join(HERE, "preview_desktop.png"), full_page=True)
            pg2.click("#tab-net"); pg2.wait_for_timeout(40)
            pg2.click("#tab-refund"); pg2.wait_for_timeout(40)
            check("run_desktop_tabs", "데스크톱 탭 3개 전환 정상", pg2.locator("#panel-refund").is_visible())
            ctx2.close()

            # ===================== 네트워크 위생 =====================
            check("net_console", "콘솔 에러 0", len(tracker.console_errors) == 0, tracker.console_errors[:3])
            check("net_pageerror", "페이지 예외 0", len(tracker.page_errors) == 0, tracker.page_errors[:3])
            check("net_failed", "실패 요청 0 (GoatCounter 제외)", len(tracker.failed_requests) == 0, tracker.failed_requests[:3])
            check("net_external", "외부 요청 GoatCounter 외 0건", len(tracker.external_requests) == 0, tracker.external_requests[:5])
            gc_hosts = {r.split(": ", 1)[1].split("?")[0] for r in tracker.gc_requests}
            check("net_goatcounter", "GoatCounter 요청 실제 발생(count.js 또는 count beacon)",
                  any("gc.zgo.at/count.js" in u for u in gc_hosts) or any("goatcounter.com/count" in u for u in gc_hosts),
                  sorted(gc_hosts))
            metrics["requests_total"] = len(tracker.requests)
            metrics["goatcounter_requests"] = len(tracker.gc_requests)

            browser.close()
    finally:
        try:
            httpd.shutdown(); httpd.server_close()
        except Exception:
            pass

    passed = sum(1 for r in results if r["ok"])
    failed = [r for r in results if not r["ok"]]
    report = {"total": len(results), "passed": passed, "failed": len(failed), "results": results,
              "metrics": metrics,
              "generated_at": datetime.now(timezone(timedelta(hours=9))).isoformat()}
    with io.open(REPORT_PATH, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"\n== {passed}/{len(results)} passed ==")
    for f in failed:
        print("FAILED:", f["id"], f["name"], "::", f["detail"])
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(run())
