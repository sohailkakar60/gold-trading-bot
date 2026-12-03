"""One place that builds and fits the model, so training and testing always use the SAME algorithm."""
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import log_loss
from sklearn.utils.class_weight import compute_sample_weight

try:
    from xgboost import XGBClassifier
    HAVE_XGB = True
except Exception:  # e.g. missing OpenMP library on an Intel Mac
    HAVE_XGB = False


def resolve_algo(cfg):
    algo = cfg.get("algorithm", "auto")
    if algo == "auto":
        algo = "xgboost" if HAVE_XGB else "hist_gb"
    if algo == "xgboost" and not HAVE_XGB:
        raise SystemExit("XGBoost cannot be loaded on this computer. Set  algorithm: hist_gb  in config.yaml.")
    if algo not in ("xgboost", "hist_gb"):
        raise SystemExit("algorithm in config.yaml must be xgboost, hist_gb or auto.")
    return algo


def fit_model(tr, va, features, algo, quick=False):
    """Fit on the training part, choose the number of rounds on the VALIDATION part. Returns (model, note)."""
    w = compute_sample_weight("balanced", tr["label"])
    if algo == "xgboost":
        model = XGBClassifier(
            objective="multi:softprob", num_class=3,
            n_estimators=60 if quick else 600, learning_rate=0.03, max_depth=4,
            subsample=0.8, colsample_bytree=0.8, min_child_weight=5, reg_lambda=2.0,
            eval_metric="mlogloss", early_stopping_rounds=40, random_state=42, n_jobs=-1,
        )
        model.fit(tr[features], tr["label"], sample_weight=w,
                  eval_set=[(va[features], va["label"])], verbose=False)
        return model, f"{model.best_iteration + 1} trees"
    best_loss, model = 1e9, None
    for n_iter in ([40] if quick else [50, 100, 200]):
        m = HistGradientBoostingClassifier(
            max_iter=n_iter, learning_rate=0.05, max_depth=4, min_samples_leaf=40,
            l2_regularization=2.0, early_stopping=False, random_state=42)
        m.fit(tr[features], tr["label"], sample_weight=w)
        loss = log_loss(va["label"], m.predict_proba(va[features]), labels=[0, 1, 2])
        if loss < best_loss:
            best_loss, model = loss, m
    return model, f"{model.max_iter} rounds"
