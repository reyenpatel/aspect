import numpy as np
import pytest
from terrain_pipeline.validate import confusion_matrix, merge_non_avalanche, score


def test_perfect_agreement():
    a = np.array([[1, 2], [3, 4]])
    s = score(a, a)
    assert s.overall_accuracy == 1.0
    assert s.f1_macro == 1.0
    assert s.class_accuracy == {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0}


def test_confusion_layout_rows_predicted_cols_reference():
    cm = confusion_matrix([1, 1, 2], [1, 2, 2])
    assert cm[0, 0] == 1  # predicted 1, reference 1
    assert cm[0, 1] == 1  # predicted 1, reference 2
    assert cm[1, 1] == 1


def test_hand_computed_metrics():
    # reference: four 1s, two 2s; predicted gets 3/4 of class 1 and 1/2 of class 2
    ref = [1, 1, 1, 1, 2, 2]
    pred = [1, 1, 1, 2, 2, 1]
    s = score(pred, ref, classes=(1, 2))
    assert s.overall_accuracy == pytest.approx(4 / 6)
    assert s.class_accuracy == {1: 0.75, 2: 0.5}
    assert s.balanced_accuracy == pytest.approx(0.625)
    # precision: class1 3/4, class2 1/2
    assert s.precision_macro == pytest.approx(0.625)


def test_nodata_and_other_values_are_ignored():
    ref = np.array([1, 2, -9999, 3])
    pred = np.array([1, 2, 3, -9999])
    s = score(pred, ref)
    assert s.n_cells == 2
    assert s.overall_accuracy == 1.0


def test_class_zero_merges_into_simple():
    assert merge_non_avalanche([0, 1, 2, -9999]).tolist() == [1, 1, 2, -9999]
    assert score([1, 1], [0, 1]).overall_accuracy == 1.0
    assert score([1, 1], [0, 1], merge_zero=False).n_cells == 1


def test_errors():
    with pytest.raises(ValueError, match="shape"):
        confusion_matrix([1, 2], [1])
    with pytest.raises(ValueError, match="no overlapping"):
        score([-9999], [1])
