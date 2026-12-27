"""Random Forest failure-risk classifier trained on the public AI4I 2020 dataset."""

from __future__ import annotations

import io
import os
import urllib.request
import zipfile
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.tree._tree import Tree

_CHECKOUT = Path(__file__).resolve().parents[2]
# Source checkout: the simulation/ folder. Installed wheel: $MOULDING_SIM_HOME, else the working directory.
ROOT = Path(os.environ.get("MOULDING_SIM_HOME")
            or (_CHECKOUT if (_CHECKOUT / "pyproject.toml").exists() else Path.cwd()))
DATA = ROOT / "data" / "ai4i2020.csv"
# One cache file per scikit-learn release: a forest pickled by one release may not load in another.
MODEL = ROOT / "models" / f"risk_rf-sklearn{sklearn.__version__}.joblib"
AI4I_URL = "https://archive.ics.uci.edu/static/public/601/ai4i+2020+predictive+maintenance+dataset.zip"
FEATURES = ["Type", "Air temperature [K]", "Process temperature [K]",
            "Rotational speed [rpm]", "Torque [Nm]", "Tool wear [min]"]


def engineer(X: np.ndarray) -> np.ndarray:
    """Append physics features: temperature difference [K], power [W], strain [min*Nm]."""
    dt = X[:, 2] - X[:, 1]
    power = X[:, 4] * X[:, 3] * 2 * np.pi / 60
    strain = X[:, 5] * X[:, 4]
    return np.column_stack([X, dt, power, strain])


def fetch_ai4i() -> None:
    """Download AI4I 2020 (CC BY 4.0, Matzka 2020) from the UCI repository if missing."""
    if DATA.exists():
        return
    DATA.parent.mkdir(exist_ok=True)
    with urllib.request.urlopen(AI4I_URL) as r, zipfile.ZipFile(io.BytesIO(r.read())) as z:
        DATA.write_bytes(z.read("ai4i2020.csv"))


def load_ai4i() -> tuple[np.ndarray, np.ndarray]:
    fetch_ai4i()
    df = pd.read_csv(DATA)
    df["Type"] = df["Type"].map({"L": 0, "M": 1, "H": 2})
    return engineer(df[FEATURES].to_numpy(float)), df["Machine failure"].to_numpy(int)


def train(seed: int = 0) -> tuple[RandomForestClassifier, dict]:
    X, y = load_ai4i()
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, stratify=y, random_state=seed)
    # n_jobs only spreads tree fitting over cores; the trees are the same as with one core.
    rf = RandomForestClassifier(n_estimators=150, min_samples_leaf=2,
                                class_weight="balanced_subsample", random_state=seed, n_jobs=-1)
    rf.fit(Xtr, ytr)
    proba = rf.predict_proba(Xte)[:, 1]
    report = classification_report(yte, proba >= 0.5, output_dict=True, zero_division=0)["1"]
    metrics = {"precision": report["precision"], "recall": report["recall"],
               "f1": report["f1-score"], "roc_auc": roc_auc_score(yte, proba)}
    rf.set_params(n_jobs=1)
    MODEL.parent.mkdir(exist_ok=True)
    joblib.dump(rf, MODEL)
    return rf, metrics


def merge_trees(trees: list) -> Tree:
    """All trees of a forest as one sklearn Tree, so one compiled `apply` call walks every tree.

    Feature n_features (one past the model's features) holds the tree index; a balanced chain of
    router nodes on it sends each sample to the root of its tree. Leaf ids are offsets into the
    merged node table; everything below the routers is the original trees, node for node.
    """
    n_features, n_router = trees[0].n_features, len(trees) - 1
    states = [t.__getstate__() for t in trees]
    offsets = np.cumsum([n_router] + [t.node_count for t in trees])[:-1]
    nodes = np.zeros(offsets[-1] + trees[-1].node_count, dtype=states[0]["nodes"].dtype)
    values = np.zeros((len(nodes),) + states[0]["values"].shape[1:])
    for s, o in zip(states, offsets):
        nd = s["nodes"].copy()
        inner = nd["left_child"] >= 0
        nd["left_child"][inner] += o
        nd["right_child"][inner] += o
        nodes[o:o + len(nd)], values[o:o + len(nd)] = nd, s["values"]
    nxt = 0

    def route(lo: int, hi: int) -> int:
        nonlocal nxt
        if hi - lo == 1:
            return offsets[lo]
        i, mid = nxt, (lo + hi) // 2
        nxt += 1
        nodes[i]["feature"], nodes[i]["threshold"] = n_features, mid - 0.5
        nodes[i]["left_child"], nodes[i]["right_child"] = route(lo, mid), route(mid, hi)
        return i

    route(0, len(trees))
    shape = (n_features + 1, np.array([values.shape[2]], dtype=np.intp), 1)
    if "split_kind" in nodes.dtype.names:
        # sklearn >= 1.10 takes per-feature category counts (-1: numeric). Zeroed router nodes
        # already hold split_kind 0 (numeric split) and an empty category bitset.
        shape += (np.full(n_features + 1, -1, dtype=np.intp),)
    merged = Tree(*shape)
    merged.__setstate__({"max_depth": n_router.bit_length() + max(t.max_depth for t in trees),
                         "node_count": len(nodes), "nodes": nodes, "values": values})
    return merged


class RiskModel:
    def __init__(self, path: Path = MODEL):
        self.rf = joblib.load(path) if path.exists() else train()[0]
        trees = [e.tree_ for e in self.rf.estimators_]
        self._merged = merge_trees(trees)
        v = self._merged.value[:, 0, :2]
        with np.errstate(invalid="ignore"):  # router nodes have no class counts; never a leaf
            self._leaf_p = v[:, 1] / v.sum(axis=1)
        self._tree_id = np.arange(len(trees), dtype=np.float32)[:, None]

    def predict(self, rows: np.ndarray) -> np.ndarray:
        """rows: raw AI4I feature columns (FEATURES order) -> P(failure).

        Same result as rf.predict_proba, but walks the merged compiled trees in a single call: far
        faster for the small batches the simulation sends, because it skips per-tree overhead.
        Per-tree probabilities are summed in tree order (cumsum, never pairwise), so the result is
        bit-identical to adding the trees one by one.
        """
        X = engineer(np.asarray(rows, float))
        n_trees, (n, k) = len(self._tree_id), X.shape
        Xr = np.empty((n_trees, n, k + 1), dtype=np.float32)
        Xr[:, :, :k] = X
        Xr[:, :, k] = self._tree_id
        p = self._leaf_p[self._merged.apply(Xr.reshape(n_trees * n, k + 1))].reshape(n_trees, n)
        return np.cumsum(p, axis=0)[-1] / n_trees


if __name__ == "__main__":
    _, m = train()
    print({k: round(v, 3) for k, v in m.items()})
