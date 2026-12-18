"""Compare joint orders after fixing both individual receiver projections."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def data(path):
    return (HERE.parent / path).read_bytes()


def projection(word):
    """Retain host boundaries, receiver order, identities and callbacks for each class."""
    return tuple(tuple(e for e in word.split() if e in ("[", "]") or e.startswith(role))
                 for role in ("X", "Y"))

def show(words):
    for word in sorted(words):
        print(" ", word)

def compare():
    rows = json.loads(data("device_20261216/scores.json"))["primary"]
    observed = {r["word"] for r in rows}
    pairs = {projection(w) for w in observed}
    assert len(rows) == len({r["case"] for r in rows}) == 40
    assert len(observed) == 36 and len(pairs) == 24
    base = "holdout_20261216/support/"
    manifest = json.loads(data(base + "manifest.json"))["graphs"]
    print("Observed executions, distinct orders, distinct paired projections", len(rows), len(observed), len(pairs))
    for setting in ["off", "on"]:
        key = "XY_" + setting
        b = data(base + key + ".json")
        assert hashlib.sha256(b).hexdigest() == manifest[key]["index_sha256"]
        model = set(json.loads(b))
        assert len(model) == manifest[key]["unique_words"]
        assert all((row["word"] in model) == bool(row[setting]) for row in rows)
        retained = {w for w in model if projection(w) in pairs}
        assert retained & observed == model & observed
        print(setting, "index", len(model), "matched executions", sum(r[setting] for r in rows),
              "retained", len(retained), "shared", len(retained & observed),
              "observed only", len(observed - retained), "model only", len(retained - observed))
        if setting == "off":
            off = model
        else:
            print("Lost observations", len((observed & off) - model))
            print("Added observations", len(observed & (model - off)))
            print("Observed only")
            show(observed - retained)
            print("Model only within observed paired projections. Validity unknown.")
            show(retained - observed)

if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run with assertions enabled")
    output = StringIO()
    with redirect_stdout(output):
        compare()
    expected = (HERE / "joint_orders.txt").read_text(encoding="utf8")
    assert output.getvalue() == expected, "Mismatch in post hoc joint orders"
    print(output.getvalue(), end="")
