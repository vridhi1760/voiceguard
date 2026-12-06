import warnings

import pytest

from voiceguard.classifier import TurnClassifier
from voiceguard.generator import generate
from voiceguard.pipeline import Auditor


@pytest.fixture(scope="session")
def auditor() -> Auditor:
    warnings.filterwarnings("ignore")
    clf = TurnClassifier().fit(generate(1500, seed=11, split="train"))
    clf.tune_thresholds(generate(500, seed=12, split="val"))
    return Auditor(clf)
