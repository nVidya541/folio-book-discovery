"""Optional PyTorch reader-preference ranker trained on first-party ratings."""

from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Iterable
from datetime import datetime

import torch
from torch import nn


class BookPreferenceRanker(nn.Module):
    """Predicts a reader rating from catalog signals; it does not invent external ratings."""

    def __init__(self) -> None:
        super().__init__()
        self.layers = nn.Sequential(nn.Linear(4, 16), nn.ReLU(), nn.Linear(16, 8), nn.ReLU(), nn.Linear(8, 1), nn.Sigmoid())

    def forward(self, features: torch.Tensor) -> torch.Tensor:
        return self.layers(features)


def feature_vector(external_rating: float, ratings_count: int, publication_year: int, current_year: int) -> list[float]:
    rating_norm = max(0.0, min(5.0, float(external_rating))) / 5.0
    count_norm = min(1.0, math.log1p(max(0, int(ratings_count))) / 10.0)
    year_norm = max(0.0, min(1.0, (int(publication_year or current_year) - 1900) / max(1, current_year - 1900)))
    has_external_rating = 1.0 if external_rating else 0.0
    return [rating_norm, count_norm, year_norm, has_external_rating]


def fit_from_csv(path: str | Path, epochs: int = 80) -> BookPreferenceRanker:
    """Train from user-rating rows with columns: external_rating, ratings_count, publication_year, user_rating."""
    examples: list[list[float]] = []
    labels: list[float] = []
    current_year = datetime.now().year
    with open(path, newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            examples.append(feature_vector(
                float(row.get("external_rating") or 0),
                int(row.get("ratings_count") or 0),
                int(row.get("publication_year") or current_year),
                current_year,
            ))
            labels.append(max(1, min(5, int(row["user_rating"]))) / 5.0)
    if len(examples) < 10:
        raise ValueError("Collect at least 10 first-party reader ratings before training the preference model.")
    model = BookPreferenceRanker()
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.01)
    features = torch.tensor(examples, dtype=torch.float32)
    targets = torch.tensor(labels, dtype=torch.float32).unsqueeze(1)
    for _ in range(epochs):
        prediction = model(features)
        loss = nn.functional.mse_loss(prediction, targets)
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
    return model


def rank_candidates(model: BookPreferenceRanker, candidates: Iterable[dict], current_year: int = 2026) -> list[dict]:
    model.eval()
    ranked = []
    with torch.no_grad():
        for book in candidates:
            features = feature_vector(book.get("rating") or 0, book.get("ratings_count") or 0, book.get("year") or current_year, current_year)
            score = float(model(torch.tensor([features], dtype=torch.float32)).item())
            ranked.append({**book, "personalized_score": round(score, 4)})
    return sorted(ranked, key=lambda item: item["personalized_score"], reverse=True)
