"""api klasyfikatora irysow (scikit-learn) wdrazane na kubernetes.

endpointy: /health (sonda), /predict (klasyfikacja), /info (metadane modelu), / (root).
konfiguracja czesciowo ze zmiennych srodowiskowych (z ConfigMap), wersja aplikacji
jest bake'owana w obrazie (APP_VERSION) - sluzy do pokazania aktualizacji kroczacej.
"""

import os
import socket

import numpy as np
from fastapi import FastAPI
from pydantic import BaseModel, Field
from sklearn.datasets import load_iris
from sklearn.linear_model import LogisticRegression

# --- konfiguracja z otoczenia ---
APP_VERSION = os.getenv("APP_VERSION", "1.0")            # wbudowana w obraz (v1 vs v2)
APP_ENV = os.getenv("APP_ENV", "local")                  # z ConfigMap
MODEL_NAME = os.getenv("MODEL_NAME", "iris-logreg")       # z ConfigMap
POD_NAME = socket.gethostname()                          # nazwa poda - widac rozkład ruchu

FEATURES = ["sepal_length", "sepal_width", "petal_length", "petal_width"]


def train_model():
    """trenuje prosty klasyfikator irysow na pelnym zbiorze (model jest lekki)."""
    data = load_iris()
    clf = LogisticRegression(max_iter=300)
    clf.fit(data.data, data.target)
    return clf, data.target_names


MODEL, CLASS_NAMES = train_model()

app = FastAPI(title="Iris API", version=APP_VERSION,
              description="klasyfikacja gatunku irysa - wdrozenie na kubernetes")


class IrisFeatures(BaseModel):
    sepal_length: float = Field(..., ge=0)
    sepal_width: float = Field(..., ge=0)
    petal_length: float = Field(..., ge=0)
    petal_width: float = Field(..., ge=0)

    def as_row(self):
        return np.array([[self.sepal_length, self.sepal_width,
                          self.petal_length, self.petal_width]])


@app.get("/")
def root():
    return {"service": "iris-api", "version": APP_VERSION, "pod": POD_NAME}


@app.get("/health")
def health():
    # uzywane przez sondy readiness/liveness
    return {"status": "ok", "version": APP_VERSION, "pod": POD_NAME}


@app.post("/predict")
def predict(features: IrisFeatures):
    idx = int(MODEL.predict(features.as_row())[0])
    proba = float(MODEL.predict_proba(features.as_row())[0][idx])
    return {
        "species": CLASS_NAMES[idx],
        "class_id": idx,
        "probability": round(proba, 4),
        "version": APP_VERSION,
        "pod": POD_NAME,
    }


@app.get("/info")
def info():
    return {
        "model": type(MODEL).__name__,
        "model_name": MODEL_NAME,
        "features": FEATURES,
        "classes": CLASS_NAMES.tolist(),
        "app_version": APP_VERSION,
        "app_env": APP_ENV,
        "pod": POD_NAME,
    }
