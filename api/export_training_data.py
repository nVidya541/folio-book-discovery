import argparse
import csv
import os
import sqlite3


parser = argparse.ArgumentParser(description="Export anonymized Folio ratings for the optional PyTorch ranker.")
parser.add_argument("--out", default="training_data.csv")
parser.add_argument("--db", default=os.getenv("FOLIO_DB_PATH", "folio.db"))
args = parser.parse_args()

with sqlite3.connect(args.db) as connection, open(args.out, "w", newline="", encoding="utf-8") as output:
    rows = connection.execute(
        """SELECT external_rating, ratings_count, publication_year, rating
           FROM reviews WHERE rating IS NOT NULL"""
    )
    writer = csv.writer(output)
    writer.writerow(["external_rating", "ratings_count", "publication_year", "user_rating"])
    writer.writerows(rows)

print(f"Exported first-party rating features without names or review text to {args.out}")
