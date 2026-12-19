"""Score an exposure-class map against an expert reference map.

Metrics mirror the reference implementation published with the validation data
(Sykes et al. 2023, OSF doi:10.17605/OSF.IO/ZXJW5, ``autoATES_validation_OSF.R``), which uses
``caret::confusionMatrix(data = map, reference = expert)`` on classes 1-4. Class 0
("non-avalanche terrain") is **merged into class 1 (simple)**, as the authors' ``*_no0`` columns do;
nodata is excluded. Checked 2026-12-19: on the authors' own comparison tables this module gives
84.64% / F1 77.46% (Bow Summit) and 75.10% / F1 71.55% (Connaught Creek), against 84.40% / 77.30%
and 74.90% / 71.38% in Toft et al. (2024), Table 5.

- overall accuracy = correct cells / all scored cells
- class accuracy   = recall per reference class (column-normalized confusion matrix)
- balanced accuracy = mean of class accuracies
- precision, recall, F1 = macro averages over classes 1-4
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import numpy.typing as npt

CLASSES = (1, 2, 3, 4)
CLASS_NAMES = {1: "simple", 2: "challenging", 3: "complex", 4: "extreme"}


@dataclass(frozen=True)
class Score:
    n_cells: int
    overall_accuracy: float
    balanced_accuracy: float
    class_accuracy: dict[int, float]
    precision_macro: float
    recall_macro: float
    f1_macro: float
    confusion: npt.NDArray[np.int64] = field(repr=False)  # rows = predicted, cols = reference


def confusion_matrix(
    predicted: npt.ArrayLike, reference: npt.ArrayLike, classes: tuple[int, ...] = CLASSES
) -> npt.NDArray[np.int64]:
    """Counts with rows = predicted class, columns = reference class (caret's layout)."""
    p = np.asarray(predicted).ravel()
    r = np.asarray(reference).ravel()
    if p.shape != r.shape:
        raise ValueError(f"shape mismatch: {p.shape} vs {r.shape}")
    idx = {c: i for i, c in enumerate(classes)}
    keep = np.isin(p, classes) & np.isin(r, classes)
    cm = np.zeros((len(classes), len(classes)), dtype=np.int64)
    pi = np.vectorize(idx.__getitem__)(p[keep]) if keep.any() else np.array([], dtype=int)
    ri = np.vectorize(idx.__getitem__)(r[keep]) if keep.any() else np.array([], dtype=int)
    np.add.at(cm, (pi, ri), 1)
    return cm


def _safe_div(a: npt.NDArray[np.float64], b: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    with np.errstate(divide="ignore", invalid="ignore"):
        out: npt.NDArray[np.float64] = np.where(b > 0, a / b, np.nan)
    return out


def merge_non_avalanche(a: npt.ArrayLike) -> npt.NDArray[np.float64]:
    """Map class 0 (non-avalanche terrain) to class 1 (simple); other values are unchanged."""
    out = np.asarray(a, dtype=float).copy()
    out[out == 0] = 1
    return out


def score(
    predicted: npt.ArrayLike,
    reference: npt.ArrayLike,
    classes: tuple[int, ...] = CLASSES,
    merge_zero: bool = True,
) -> Score:
    """Score ``predicted`` against ``reference``; cells outside ``classes`` are ignored."""
    if merge_zero:
        predicted, reference = merge_non_avalanche(predicted), merge_non_avalanche(reference)
    cm = confusion_matrix(predicted, reference, classes)
    total = int(cm.sum())
    if total == 0:
        raise ValueError("no overlapping cells with valid classes")
    diag = np.diag(cm).astype(float)
    recall = _safe_div(diag, cm.sum(axis=0).astype(float))
    precision = _safe_div(diag, cm.sum(axis=1).astype(float))
    f1 = _safe_div(2 * precision * recall, precision + recall)
    return Score(
        n_cells=total,
        overall_accuracy=float(diag.sum() / total),
        balanced_accuracy=float(np.nanmean(recall)),
        class_accuracy={c: float(v) for c, v in zip(classes, recall, strict=True)},
        precision_macro=float(np.nanmean(precision)),
        recall_macro=float(np.nanmean(recall)),
        f1_macro=float(np.nanmean(f1)),
        confusion=cm,
    )
