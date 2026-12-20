#!/usr/bin/env python3
"""
Date-sliced tweet scraper

Scrapes tweets while ensuring an even distribution across the date range.

USAGE:
    python tweet_scraper.py "<query>" <start_date> <end_date> <max_tweets> [--blipbird]
    --blipbird uses BLIPBIRD_API_KEY. Pages are billed before the local limits.

EXAMPLE:
    python tweet_scraper.py "PLTR OR $PLTR" 2024-10-01 2024-10-02 100
"""

import argparse
import os
import requests
import pandas as pd
from dotenv import load_dotenv
import logging
from datetime import datetime, timedelta

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


def scrape_tweets(api_key: str, query: str, start_date: str, end_date: str, max_tweets=150000, *, blipbird=False):
    """
    Scrape tweets with a per-day limit to distribute results evenly.

    :param api_key: TwitterAPI.io API key.
    :param query: The search query (e.g., "PLTR OR $PLTR").
    :param start_date: Start date (YYYY-MM-DD).
    :param end_date: End date (YYYY-MM-DD).
    :param max_tweets: Maximum number of tweets to retrieve in total.
    :return: List of tweet dicts.
    """
    if blipbird:
        if api_key is not None:
            raise ValueError("Do not pass a TwitterAPI.io key in Blipbird mode")
        api_key = os.getenv("BLIPBIRD_API_KEY", "").strip()
        if not api_key:
            raise ValueError("Set BLIPBIRD_API_KEY for --blipbird")
        base_url = "https://api.blipbird.com/twitter/tweet/advanced_search"
    else:
        base_url = "https://api.twitterapi.io/twitter/tweet/advanced_search"
    tweets_data = []
    total_tweets = 0
    daily_limit = min(1000, max_tweets)  # Max tweets per day

    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
    end_dt = datetime.strptime(end_date, "%Y-%m-%d")

    while start_dt <= end_dt and total_tweets < max_tweets:
        day_str = start_dt.strftime("%Y-%m-%d")
        next_day_str = (start_dt + timedelta(days=1)).strftime("%Y-%m-%d")  # Ensures full-day coverage
        logging.info(f"Fetching up to {daily_limit} tweets for {day_str}...")

        # Correct query format that worked in previous version
        query_with_time = f"({query}) since:{day_str} until:{next_day_str} -filter:replies lang:en"
        tweet_count = 0
        next_cursor = None
        seen_cursors = set()

        while tweet_count < daily_limit and total_tweets < max_tweets:
            params = {
                "query": query_with_time,
                "queryType": "Latest",
                "max_results": min(100, daily_limit - tweet_count),
                "cursor": next_cursor if next_cursor else None
            }
            headers = {"X-API-Key": api_key}

            logging.info(f"Query: {query_with_time}")  # Debugging: Log actual query
            if blipbird:
                params.pop("max_results")
            response = requests.get(
                base_url, headers=headers, params={k: v for k, v in params.items() if v is not None},
                timeout=30, allow_redirects=False,
            )
            if response.status_code != 200:
                raise RuntimeError(f"Search for {day_str} failed (HTTP {response.status_code})")

            data = response.json()
            if data.get("status") == "error" or not isinstance(data.get("tweets"), list):
                raise RuntimeError(f"Invalid search page for {day_str}")

            if not data['tweets']:
                logging.info(f"No tweets found for {day_str}. Moving to next day.")
                break  # Move to next day

            for tweet in data['tweets']:
                tweets_data.append({
                    "date": tweet.get('createdAt', 'UNKNOWN_DATE'),
                    "content": tweet.get('text', ''),
                    "retweetCount": tweet.get('retweetCount', 0),
                    "likeCount": tweet.get('likeCount', 0),
                    "replyCount": tweet.get('replyCount', 0),
                    "username": tweet.get('author', {}).get('userName', 'unknown')
                })
                tweet_count += 1
                total_tweets += 1

                if total_tweets >= max_tweets or tweet_count >= daily_limit:
                    break  # Stop if we hit max tweets

            next_cursor = data.get('next_cursor', None)
            if not next_cursor or not data.get("has_next_page", True):
                break
            if next_cursor in seen_cursors:
                raise RuntimeError(f"Repeated search cursor for {day_str}")
            seen_cursors.add(next_cursor)

        start_dt += timedelta(days=1)  # Move to next day

    logging.info(f"Total tweets retrieved: {len(tweets_data)}")
    return tweets_data[:max_tweets]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("start_date")
    parser.add_argument("end_date")
    parser.add_argument("max_tweets", type=int)
    parser.add_argument("--blipbird", action="store_true", help="Use paid search with BLIPBIRD_API_KEY")
    args = parser.parse_args()
    query, start_date, end_date = args.query, args.start_date, args.end_date
    load_dotenv()
    api_key = None if args.blipbird else os.getenv("TWITTERAPI_IO_KEY")
    if not args.blipbird and not api_key:
        parser.error("Set TWITTERAPI_IO_KEY for the legacy provider")

    tweets = scrape_tweets(api_key, query, start_date, end_date, args.max_tweets, blipbird=args.blipbird)
    if not tweets:
        logging.warning("No tweets found. Existing CSV left unchanged.")
        return
    df = pd.DataFrame(tweets)
    
    # Save results to CSV
    output_filename = f"tweets_{query.replace(' ', '_')}_{start_date}_{end_date}.csv"
    output_path = os.path.join("data", "price_prediction_data", output_filename)
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    df.to_csv(output_path, index=False)
    logging.info(f"Saved {len(df)} tweets to {output_path}")

if __name__ == "__main__":
    main()
