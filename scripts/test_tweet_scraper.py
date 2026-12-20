import os
import sys
import unittest
from unittest.mock import Mock, patch

import tweet_scraper as scraper


def page(text, more=True):
    return Mock(status_code=200, json=Mock(return_value={
        "tweets": [{"text": text, "author": {"userName": "example"}}],
        "has_next_page": more, "next_cursor": "next+/=",
    }))


@patch.dict(os.environ, {"BLIPBIRD_API_KEY": "new", "TWITTERAPI_IO_KEY": "old"}, clear=True)
@patch.object(scraper.requests, "get")
class DateSearch(unittest.TestCase):
    def collect(self, limit=5):
        return scraper.scrape_tweets(None, "demo", "2025-01-01", "2025-01-02", limit, blipbird=True)

    def test_cursor_is_scoped_to_the_day(self, get):
        get.side_effect = [page("first"), page("second", False), page("third")]
        rows = self.collect(3)
        self.assertEqual([row["content"] for row in rows], ["first", "second", "third"])
        self.assertEqual(rows[0]["username"], "example")
        calls = get.call_args_list
        self.assertEqual(calls[1].kwargs["params"]["cursor"], "next+/=")
        self.assertNotIn("cursor", calls[2].kwargs["params"])
        self.assertIn("since:2025-01-02 until:2025-01-03", calls[2].kwargs["params"]["query"])
        for call in calls:
            self.assertEqual(call.args[0], "https://api.blipbird.com/twitter/tweet/advanced_search")
            self.assertEqual(call.kwargs["headers"], {"X-API-Key": "new"})
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertNotIn("max_results", call.kwargs["params"])

    def test_partial_interval_does_not_replace_csv(self, get):
        argv = ["scraper", "demo", "2025-01-01", "2025-01-02", "10", "--blipbird"]
        get.side_effect = [page("first", False), Mock(status_code=402)]
        with patch.object(sys, "argv", argv), patch.object(scraper, "load_dotenv"), \
                patch.object(scraper.pd.DataFrame, "to_csv") as save:
            with self.assertRaisesRegex(RuntimeError, "402"):
                scraper.main()
            save.assert_not_called()

    def test_missing_key_and_cycle(self, get):
        with patch.dict(os.environ, BLIPBIRD_API_KEY=""), self.assertRaises(ValueError):
            self.collect()
        get.assert_not_called()
        get.return_value = page("same")
        with self.assertRaisesRegex(RuntimeError, "Repeated"):
            self.collect()
        self.assertEqual(get.call_count, 2)

    def test_legacy_410_ends_the_run(self, get):
        get.return_value = Mock(status_code=410)
        with self.assertRaisesRegex(RuntimeError, "410"):
            scraper.scrape_tweets("old", "demo", "2025-01-01", "2025-01-02")
        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], "https://api.twitterapi.io/twitter/tweet/advanced_search")
        self.assertEqual(get.call_args.kwargs["headers"], {"X-API-Key": "old"})
