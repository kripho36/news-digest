import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from collect_news import KST, korean_subject, canonical
from publish import prepare, copy_matches


class MorningTests(unittest.TestCase):
    def test_source_numbers_and_names(self):
        self.assertTrue(copy_matches("800,000 merchants","가맹점주 약 80만 명"))
        self.assertFalse(copy_matches("800,000 merchants","가맹점주 약 8만 명"))
        self.assertFalse(copy_matches("Nintendo Wii at 20","니콘 위이 20주년"))
        self.assertTrue(copy_matches("Nintendo Wii at 20","닌텐도 Wii 20주년"))

    def test_country_and_partial_transliteration(self):
        self.assertFalse(copy_matches("Australia's biggest supermarket", "오스트리아 최대 슈퍼마켓"))
        self.assertTrue(copy_matches("Australia's biggest supermarket", "호주 최대 슈퍼마켓"))
        self.assertFalse(copy_matches("Senate rejects motion", "스enate, 안건 부결"))

    def test_coverage(self):
        self.assertTrue(korean_subject("South Korea's central bank raises rates","","","external"))
        self.assertTrue(korean_subject("Samsung workers reach deal","","","external"))
        self.assertFalse(korean_subject("North Korea seeks new ships","A Seoul analyst commented","","external"))
        self.assertFalse(korean_subject("Indonesia quake","Residents were evacuated","","external"))
        self.assertFalse(korean_subject("Japan votes","SEOUL, Dec. 8 (Yonhap) -- Japanese voters cast ballots.","","domestic"))
        self.assertFalse(korean_subject("India wants to be a chip powerhouse","India hopes to compete with South Korea.","","external"))
        self.assertFalse(canonical("https://example.com/"))
        self.assertEqual(canonical("https://www.bbc.co.uk/news/articles/a?utm_source=r"),"https://www.bbc.com/news/articles/a")

    def test_retry_preserves_published_file(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"catalog.json"
            p.write_text('{"editions":[{"date":"2026-12-08"}],"articles":[]}',encoding="utf-8")
            saved=p.read_bytes()
            now=datetime(2026,12,8,6,tzinfo=KST)
            with patch("publish.collect",side_effect=RuntimeError("피드 실패")) as collect:
                prepare(p,now)
                collect.assert_not_called()
                with self.assertRaises(RuntimeError):prepare(p,now+timedelta(days=1))
            self.assertEqual(p.read_bytes(),saved)


if __name__=="__main__":unittest.main()
