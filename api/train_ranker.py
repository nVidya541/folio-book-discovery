import argparse

import torch

from ranker import fit_from_csv


parser = argparse.ArgumentParser(description="Train the Folio reader-preference ranker.")
parser.add_argument("ratings_csv", help="CSV of first-party review ratings and catalog features.")
parser.add_argument("--out", default="book-ranker.pt")
args = parser.parse_args()

model = fit_from_csv(args.ratings_csv)
torch.save(model.state_dict(), args.out)
print(f"Saved trained preference model to {args.out}")
