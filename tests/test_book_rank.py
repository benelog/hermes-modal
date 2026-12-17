from pathlib import Path
import importlib.util
import sys
import tempfile
import unittest


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "book_rank.py"
spec = importlib.util.spec_from_file_location("book_rank", MODULE_PATH)
book_rank = importlib.util.module_from_spec(spec)
sys.modules["book_rank"] = book_rank  # dataclass가 모듈을 조회하므로 등록 필요
spec.loader.exec_module(book_rank)

YES24_PRODUCT = """
<span class="gd_sellNum">
    <em class="divi">|</em>
    판매지수 1,738 <a href="javascript:void(0);" class="bgYUI ico_comm ico_help">판매지수란?</a>
</span>
<script>
$.get("/Product/addModules/BestSellerRank_Book/199971666/?categoryNumber=001001003032004&FreePrice=N", function (data) {
</script>
"""

YES24_MODULE = """
<span class="gd_best gd_best_tp02">
    <dl>
        <dt>베스트</dt>
        <dd>
            <a href="javascript:void(0)" onclick="openUrl('/product/category/bestseller?CategoryNumber=001001003&amp;SumGb=02','Pcode','003_008')">IT 모바일 84위</a>
                <em class="divi">|</em>
            IT 모바일 top100 1주
        </dd>
    </dl>
</span>
"""

ALADIN_PRODUCT = """
<div id="wa_product_top1_wa_Top_Ranking_pnlRanking" class="info_list">
    <div class="Ere_fs15 Ere_ht18"><a href="/shop/common/wbest.aspx?BranchType=1&BestType=Bestseller&cid=351">컴퓨터/모바일 주간 85위</a><span class="Ere_PR10"></span>|<div>Sales Point : <strong>500</strong></div></div>
</div>
"""

KYOBO_PRODUCT = """
<div class="flex items-center gap-1"><a draggable="false" class="flex items-center gap-1" href="https://store.kyobobook.co.kr/bestseller/online/weekly/domestic/33"><div class="flex"><svg width="24"><path d="M1 2"/></svg><span>주간베스트</span><span>컴퓨터/IT</span> <span>117</span><span>위</span></div></a></div>
"""


def fake_get(pages):
    def get(url, referer=None, headers=None):
        for key, body in pages.items():
            if key in url:
                return body
        raise AssertionError(f"unexpected url {url}")
    return get


class ParserTests(unittest.TestCase):
    def test_yes24_reads_module_then_rank(self):
        get = fake_get({"addModules": YES24_MODULE, "goods/199971666": YES24_PRODUCT})
        r = book_rank.fetch_yes24("https://www.yes24.com/product/goods/199971666", get)
        self.assertEqual((r.category, r.rank, r.note), ("IT 모바일", 84, "IT 모바일 top100 1주"))
        self.assertEqual(r.sales_index, 1738)

    def test_yes24_keeps_sales_index_when_rank_module_fails(self):
        def get(url, referer=None, headers=None):
            if "addModules" in url:
                raise TimeoutError("timed out")
            return YES24_PRODUCT

        r = book_rank.fetch_yes24("https://www.yes24.com/product/goods/199971666", get)
        self.assertEqual((r.rank, r.sales_index), (None, 1738))
        self.assertIn("TimeoutError", r.error)

    def test_yes24_sales_index_missing(self):
        self.assertIsNone(book_rank.parse_yes24_sales_index("<a>판매지수란?</a>"))

    def test_yes24_empty_module_means_no_rank(self):
        r = book_rank.parse_yes24_rank("")
        self.assertIsNone(r.rank)
        self.assertIsNone(r.error)

    def test_aladin_splits_period_from_category(self):
        r = book_rank.parse_aladin_rank(ALADIN_PRODUCT)
        self.assertEqual((r.category, r.rank, r.note), ("컴퓨터/모바일", 85, "주간"))

    def test_kyobo_reads_bestseller_link(self):
        r = book_rank.parse_kyobo_rank(KYOBO_PRODUCT)
        self.assertEqual((r.category, r.rank, r.note), ("컴퓨터/IT", 117, "주간"))

    def test_kyobo_blank_response_falls_back_to_reader(self):
        calls = []

        def get(url, referer=None, headers=None):
            calls.append((url, headers))
            return "" if len(calls) == 1 else KYOBO_PRODUCT

        r = book_rank.fetch_kyobo("https://product.kyobobook.co.kr/detail/x", get)
        self.assertEqual((r.category, r.rank, r.error), ("컴퓨터/IT", 117, None))
        self.assertEqual(calls[1][0], "https://r.jina.ai/https://product.kyobobook.co.kr/detail/x")
        self.assertIn("/bestseller/", calls[1][1]["X-Target-Selector"])

    def test_kyobo_reports_both_failures(self):
        def get(url, referer=None, headers=None):
            if url.startswith("https://r.jina.ai/"):
                raise TimeoutError("timed out")
            return ""

        r = book_rank.fetch_kyobo("https://product.kyobobook.co.kr/detail/x", get)
        self.assertIsNone(r.rank)
        self.assertIn("빈 응답", r.error)
        self.assertIn("우회: TimeoutError", r.error)

    def test_kyobo_page_without_bestseller_links_is_error_not_unranked(self):
        def get(url, referer=None, headers=None):
            return "" if "jina" not in url else "<html><body>Rate limit</body></html>"

        r = book_rank.fetch_kyobo("https://product.kyobobook.co.kr/detail/x", get)
        self.assertIn("베스트셀러 영역 없음", r.error)

    def test_kyobo_unranked_page_is_not_error(self):
        menu_only = '<a href="https://store.kyobobook.co.kr/bestseller/online/daily">베스트</a>'
        r = book_rank.fetch_kyobo("https://product.kyobobook.co.kr/detail/x", lambda url, **kw: menu_only)
        self.assertEqual((r.rank, r.error), (None, None))

    def test_collect_all_isolates_failures(self):
        def get(url, referer=None, headers=None):
            if "aladin" in url:
                raise TimeoutError("timed out")
            if "kyobo" in url:
                return KYOBO_PRODUCT
            return YES24_MODULE if "addModules" in url else YES24_PRODUCT
        results = book_rank.collect_all(get)
        self.assertEqual(results["yes24"].rank, 84)
        self.assertEqual(results["kyobo"].rank, 117)
        self.assertIn("TimeoutError", results["aladin"].error)


def rank(category, n, **kw):
    return book_rank.StoreRank("x", category, n, **kw)


class HistoryTests(unittest.TestCase):
    def build(self):
        recs = []
        recs = book_rank.upsert_record(recs, "2026-11-17", {"yes24": rank("IT 모바일", 90), "aladin": rank("컴퓨터/모바일", 85)}, "t")
        recs = book_rank.upsert_record(recs, "2026-11-18", {"yes24": rank("IT 모바일", 84), "aladin": rank("프로그래밍 언어", 12)}, "t")
        return recs

    def test_upsert_replaces_same_date_and_sorts(self):
        recs = self.build()
        recs = book_rank.upsert_record(recs, "2026-11-16", {"yes24": rank("IT 모바일", 99)}, "t")
        recs = book_rank.upsert_record(recs, "2026-11-18", {"yes24": rank("IT 모바일", 80)}, "t")
        self.assertEqual([r["date"] for r in recs], ["2026-11-16", "2026-11-17", "2026-11-18"])
        self.assertEqual(recs[-1]["stores"]["yes24"]["rank"], 80)

    def test_delta_and_category_change(self):
        latest = book_rank.annotate(self.build())[-1]["stores"]
        self.assertEqual(latest["yes24"]["delta"], 6)
        self.assertEqual(latest["aladin"]["category_changed_from"], "컴퓨터/모바일")
        self.assertNotIn("delta", latest["aladin"])

    def test_failed_day_is_skipped_for_comparison(self):
        recs = self.build()
        recs = book_rank.upsert_record(recs, "2026-11-19", {"yes24": book_rank.StoreRank("yes24", error="x")}, "t")
        recs = book_rank.upsert_record(recs, "2026-11-20", {"yes24": rank("IT 모바일", 80)}, "t")
        self.assertEqual(book_rank.annotate(recs)[-1]["stores"]["yes24"]["delta"], 4)

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "history.json"
            book_rank.save_history(path, self.build())
            self.assertEqual(book_rank.load_history(path), self.build())

    def test_telegram_message_mentions_change_and_link(self):
        msg = book_rank.format_telegram_message(self.build(), "2026-11-18", "https://example/page")
        self.assertIn("YES24: IT 모바일 84위 (▲6)", msg)
        self.assertIn("교보문고: 수집 실패", msg)
        self.assertIn("집계 부문 변경", msg)
        self.assertIn("알라딘: 컴퓨터/모바일 → 프로그래밍 언어", msg)
        self.assertIn("https://example/page", msg)

    def test_html_table_has_rows_newest_first(self):
        page = book_rank.render_html(self.build())
        self.assertLess(page.index("2026-11-18"), page.index("2026-11-17"))
        self.assertIn("부문 변경: 컴퓨터/모바일 → 프로그래밍 언어", page)
        self.assertIn('class="changed"', page)

    def test_sales_index_shown_with_delta_even_without_rank(self):
        recs = self.build()  # 판매지수 수집 이전 기록
        self.assertNotIn("sales_index", recs[-1]["stores"]["yes24"])
        days = [
            ("2026-11-19", rank("IT 모바일", 84, sales_index=1700)),
            ("2026-11-20", rank(None, None, sales_index=1738)),
            ("2026-11-21", rank(None, None, error="x", sales_index=700)),
        ]
        for date, result in days:
            recs = book_rank.upsert_record(recs, date, {"yes24": result}, "t")
        first, second, third = [r["stores"]["yes24"] for r in book_rank.annotate(recs)[-3:]]
        self.assertNotIn("sales_delta", first)
        self.assertEqual((second["sales_delta"], third["sales_delta"]), (38, -1038))
        page = book_rank.render_html(recs)
        self.assertIn('<div class="sales">판매지수 1,700</div>', page)
        self.assertIn('순위 없음<div class="sales">판매지수 1,738 <span class="delta up">▲38</span></div>', page)
        self.assertIn('수집 실패<div class="sales">판매지수 700 <span class="delta down">▼1,038</span></div>', page)
        self.assertIn("84위 (-)\n  ↳ 판매지수 1,700\n", book_rank.format_telegram_message(recs, "2026-11-19"))
        self.assertIn("순위 없음 (순위권 이탈)\n  ↳ 판매지수 1,738 (▲38)\n", book_rank.format_telegram_message(recs, "2026-11-20"))
        self.assertIn("\n  ↳ 판매지수 700 (▼1,038)\n", book_rank.format_telegram_message(recs, "2026-11-21"))

    def test_html_empty_history(self):
        self.assertIn("아직 수집된 기록이 없습니다", book_rank.render_html([]))


class ManualInputTests(unittest.TestCase):
    def test_rank_only_uses_previous_category(self):
        date, r = book_rank.parse_manual_input("117", "컴퓨터/IT")
        self.assertIsNone(date)
        self.assertEqual((r.category, r.rank, r.note, r.manual), ("컴퓨터/IT", 117, "주간", True))

    def test_category_date_and_suffix(self):
        date, r = book_rank.parse_manual_input("2026-11-18 컴퓨터/IT 117위", None)
        self.assertEqual((date, r.category, r.rank), ("2026-11-18", "컴퓨터/IT", 117))
        _, r = book_rank.parse_manual_input("IT 일반 3 위", "컴퓨터/IT")
        self.assertEqual((r.category, r.rank), ("IT 일반", 3))

    def test_no_rank(self):
        _, r = book_rank.parse_manual_input("없음", "컴퓨터/IT")
        self.assertIsNone(r.rank)
        self.assertIsNone(r.error)

    def test_invalid_or_missing_category(self):
        with self.assertRaises(ValueError):
            book_rank.parse_manual_input("abc", "컴퓨터/IT")
        with self.assertRaises(ValueError):
            book_rank.parse_manual_input("117", None)

    def test_auto_failure_keeps_manual_value(self):
        recs = book_rank.upsert_record([], "2026-11-18", {
            "yes24": rank("IT 모바일", 84),
            "kyobo": book_rank.StoreRank("kyobo", error="빈 응답"),
        }, "t1")
        _, manual = book_rank.parse_manual_input("컴퓨터/IT 117", None)
        recs = book_rank.upsert_record(recs, "2026-11-18", {"kyobo": manual}, "t1")
        self.assertEqual(recs[0]["stores"]["yes24"]["rank"], 84)  # 다른 서점은 유지
        recs = book_rank.upsert_record(recs, "2026-11-18", {
            "yes24": rank("IT 모바일", 80),
            "kyobo": book_rank.StoreRank("kyobo", error="빈 응답"),
        }, "t2")
        stores = recs[0]["stores"]
        self.assertEqual(stores["yes24"]["rank"], 80)
        self.assertEqual((stores["kyobo"]["rank"], stores["kyobo"]["manual"]), (117, True))
        msg = book_rank.format_telegram_message(recs, "2026-11-18")
        self.assertIn("교보문고: 컴퓨터/IT 주간 117위 (수동)", msg)

    def test_failure_message_has_kyobo_hint_and_product_link(self):
        recs = book_rank.upsert_record([], "2026-11-18", {"kyobo": book_rank.StoreRank("kyobo", error="x")}, "t")
        msg = book_rank.format_telegram_message(recs, "2026-11-18")
        self.assertIn("/kyobo 117", msg)
        self.assertIn("↳ 확인: https://product.kyobobook.co.kr/detail/S000221888579", msg)

    def test_last_category_skips_errors(self):
        recs = book_rank.upsert_record([], "2026-11-17", {"kyobo": rank("컴퓨터/IT", 120)}, "t")
        recs = book_rank.upsert_record(recs, "2026-11-18", {"kyobo": book_rank.StoreRank("kyobo", error="x")}, "t")
        self.assertEqual(book_rank.last_category(recs, "kyobo"), "컴퓨터/IT")


class PluginTests(unittest.TestCase):
    def test_registers_kyobo_command_and_shows_usage(self):
        import asyncio
        path = MODULE_PATH.parent / "plugins" / "book-rank" / "__init__.py"
        pspec = importlib.util.spec_from_file_location("book_rank_plugin", path)
        plugin = importlib.util.module_from_spec(pspec)
        pspec.loader.exec_module(plugin)
        registered = {}

        class Ctx:
            def register_command(self, name, handler, description="", args_hint=""):
                registered[name] = handler

        plugin.register(Ctx())
        self.assertIn("kyobo", registered)
        self.assertIn("/kyobo 117", asyncio.run(registered["kyobo"]("  ")))


if __name__ == "__main__":
    unittest.main()
