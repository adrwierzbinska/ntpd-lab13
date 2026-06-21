# LAB13 — Orkiestracja kontenerów w Kubernetes

Wdrożenie skonteneryzowanego API modelu ML (klasyfikator irysów, FastAPI: `/predict`,
`/health`, `/info`) na lokalnym klastrze Kubernetes (kind): Deployment + Service,
skalowanie i samonaprawianie, aktualizacja krocząca i rollback, sondy zdrowia, limity
zasobów, ConfigMap oraz autoskalowanie poziome (HPA).

## Struktura

```
Lab13/
├── app.py                  # API FastAPI (LogisticRegression, /predict, /health, /info)
├── Dockerfile              # obraz aplikacji (ARG APP_VERSION -> 1.0 / 2.0)
├── requirements.txt
└── k8s/
    ├── kind-config.yaml    # klaster kind z mapowaniem NodePort 30090 na host
    ├── namespace.yaml      # namespace iris
    ├── configmap.yaml      # APP_ENV, MODEL_NAME (wstrzykiwane jako env)
    ├── deployment.yaml     # Deployment: repliki, sondy, limity, envFrom ConfigMap
    ├── service.yaml        # Service NodePort (30090)
    └── hpa.yaml            # HorizontalPodAutoscaler (CPU 60%, 2–6 replik)
```

## Uruchomienie

```bash
# 1. klaster (kind) + sprawdzenie
kind create cluster --config k8s/kind-config.yaml
kubectl get nodes

# 2. obraz aplikacji (dwie wersje) i zaladowanie do klastra
docker build --build-arg APP_VERSION=1.0 -t iris-api:1.0 .
docker build --build-arg APP_VERSION=2.0 -t iris-api:2.0 .   # do rolling update
kind load docker-image iris-api:1.0 --name iris
kind load docker-image iris-api:2.0 --name iris

# 3. wdrozenie
kubectl apply -f k8s/namespace.yaml -f k8s/configmap.yaml -f k8s/deployment.yaml -f k8s/service.yaml
kubectl rollout status deployment/iris-api -n iris

# 4. test (NodePort 30090 zmapowany na localhost)
curl http://localhost:30090/health
curl -X POST http://localhost:30090/predict \
  -H "Content-Type: application/json" \
  -d '{"sepal_length":5.1,"sepal_width":3.5,"petal_length":1.4,"petal_width":0.2}'

# 5. (ocena 5) autoskalowanie — wymaga metrics-server
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
kubectl patch deployment metrics-server -n kube-system --type='json' \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
kubectl apply -f k8s/hpa.yaml
```

---

## Zad. 1 — środowisko (wersja Kubernetes i sposób uruchomienia)

- Klaster lokalny: kind v0.32.0 na Dockerze; `kubectl` v1.34.1.
- Wersja Kubernetes (serwer): v1.36.1 (obraz węzła `kindest/node:v1.36.1`).
- Uruchomienie: `kind create cluster --config k8s/kind-config.yaml` — pojedynczy węzeł
  `control-plane`, w konfiguracji zmapowano NodePort `30090` na port hosta, więc usługa
  jest osiągalna pod `http://localhost:30090`.

![Uruchomienie klastra kind](screenshots/zad1_cluster.png)

## Zad. 2 — obraz kontenera (nazwa i tag)

- Obraz: `iris-api:1.0` oraz `iris-api:2.0` (ta sama aplikacja, różna wartość
  `APP_VERSION` wbudowana przez `--build-arg`, by zademonstrować aktualizację kroczącą).
- Obrazy załadowano lokalnie do klastra (`kind load docker-image`), więc nie są pobierane
  z zewnętrznego rejestru (`imagePullPolicy: IfNotPresent`).

![Budowa i załadowanie obrazu](screenshots/zad2_image.png)

## Zad. 3 — Deployment, Service i test endpointu

Deployment uruchamia 2 repliki, Service typu `NodePort` udostępnia je w klastrze i na
zewnątrz. Endpoint predykcji działa, a odpowiedzi zawierają nazwę poda — widać, że ruch
jest rozkładany między repliki (`/predict` trafia raz do jednej, raz do drugiej repliki).

![Deployment i Service](screenshots/zad3_deploy.png)

![Test endpointów](screenshots/zad3_endpoint.png)

## Zad. 4 — skalowanie, aktualizacja krocząca i rollback

Skalowanie i samonaprawianie. Po `kubectl scale --replicas=4` ReplicaSet utworzył
2 dodatkowe pody (najpierw `0/1`, dopóki nie przeszły readiness, potem `1/1`). Po ręcznym
usunięciu poda klaster natychmiast (w ~1 s) utworzył nową replikę, utrzymując zadaną
liczbę 4 — to mechanizm samonaprawiania (stan pożądany ≠ bieżący → kontroler dąży do zgodności).

![Skalowanie i samonaprawianie](screenshots/zad4_scaling.png)

Aktualizacja krocząca i rollback. `kubectl set image ... iris-api:2.0` uruchomił
rolling update: nowy pod (v2.0) był tworzony i dopiero po przejściu readiness stary pod
(v1.0) usuwany. Dzięki `maxUnavailable: 0` liczba dostępnych podów nie spadła poniżej
żądanej.

Aktualizację wykonano przy stałej dostępności API: równolegle sonda biła
w `/health` co 0,2 s. Na 79 żądań 77 zwróciło `HTTP 200`; dwa (`HTTP 000`) to
chwilowe resety połączenia TCP na NodePort w momencie przełączania endpointów — nie
przestój aplikacji (Deployment cały czas miał komplet gotowych podów). W odpowiedziach
widać płynne przejście: 63 z wersji `1.0`, następnie 14 z wersji `2.0`.

![Rolling update z pomiarem dostępności](screenshots/zad4_rolling_update.png)

`kubectl rollout undo` przywrócił wersję `1.0` (analogiczny przebieg kroczący w drugą
stronę); `rollout history` pokazuje kolejne rewizje.

![Rollback](screenshots/zad4_rollback.png)

## Zad. 5 — konfiguracja, sondy, limity oraz wymagane różnice

Pody mają sondy `readiness`/`liveness` na `/health`, żądania i limity CPU/pamięci oraz
konfigurację wstrzykiwaną z `ConfigMap` jako zmienne środowiskowe (`APP_ENV`, `MODEL_NAME`).

![Sondy, limity, ConfigMap](screenshots/zad5_config.png)

Autoskalowanie poziome:  Po włączeniu `metrics-server` i utworzeniu HPA
(CPU 60%, 2–6 replik) wygenerowano obciążenie (40 równoległych żądań `/predict`). Zużycie
CPU wzrosło do ~380%/60%, a HPA przeskalował wdrożenie 2 → 4 → 6 replik w ~1 min i
utrzymał 6 podów pod obciążeniem; po jego zdjęciu wraca do 2 (okno stabilizacji ~5 min).

![HPA pod obciążeniem](screenshots/zad5_hpa.png)

### Różnice pojęciowe

Pojedynczy kontener Docker a wdrożenie w Kubernetes: Pojedynczy kontener to jeden
proces na jednym hoście — gdy padnie, nie wstaje sam, nie skaluje się i nie ma
load-balancingu. Kubernetes zarządza *zbiorem* podów w sposób deklaratywny: utrzymuje
zadaną liczbę replik, sam odtwarza padnięte pody (samonaprawianie), rozkłada ruch przez
Service, umożliwia skalowanie, rolling update i rollback bez przerw.

Podejście deklaratywne a imperatywne:  Deklaratywne (manifesty YAML + `kubectl apply`)
opisuje *stan pożądany* — Kubernetes sam doprowadza klaster do tego stanu; konfiguracja
jest wersjonowalna i powtarzalna. Imperatywne (`kubectl scale`, `kubectl set image`,
`kubectl delete` ad-hoc) to pojedyncze komendy „zrób to teraz" — szybkie do eksperymentów,
ale ulotne i trudne do odtworzenia. Tu manifesty są deklaratywne, a komendy z Zad. 4
imperatywne.

Sonda `readiness` a `liveness`: `readiness` decyduje, czy pod jest gotowy przyjmować
ruch — dopóki nie przejdzie, Service nie kieruje do niego żądań (kluczowe przy starcie
i podczas rolling update). `liveness` decyduje, czy kontener żyje — po jej
niepowodzeniu Kubernetes restartuje kontener. Readiness chroni użytkownika przed
trafieniem do nieprzygotowanego poda, liveness leczy zawieszony proces.
