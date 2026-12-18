# START HERE - CampaignInsight : project guide and deliverables map

CampaignInsight est une plateforme d'analyse marketing : des events simulés (impressions, clicks, conversions) sont stockés dans MongoDB, les KPIs (CTR, conversion rate, revenue, CPC, CPA, ROI) sont calculés par des aggregation pipelines, et un dashboard Streamlit les affiche.

**Auteurs :** Hanan et Youssra

## Livrables demandés : où les trouver

| Livrable | Fichier(s) | Contenu |
|---|---|---|
| **Modèle MongoDB** | `docs/MongoDB_data_model.md` | Les 4 collections avec un exemple de document, les références, les choix de conception, les indexes et la schema validation |
| **Scripts de génération des données** | `generate_data.py`, `config.py` | Création de la base (collections, schema validation, indexes) et simulation du funnel : 86,000 impressions, 1,660 clicks, 117 conversions (seed 42) |
| **Requêtes d'agrégation** | `docs/Aggregation_queries.md`, `analytics.py` | Les pipelines MongoDB expliqués étape par étape (copiables dans mongosh), et leur exécution en Python |
| **Tableau de bord** | `dashboard.py` | Dashboard Streamlit : filtres (période, channel, campaign), KPI cards, ranking, graphiques |
| **Documentation des indicateurs** | `docs/KPI_documentation.md` | Formule, signification et exemple de chaque KPI, règles de calcul, résultats réels, limitations |
| **Rapport technique (PDF)** | `docs/Technical_report.pdf` | Rapport complet du projet |
| **Données de démonstration** | `data/` | Les 4 collections exportées en JSON (campaigns, impressions, clicks, conversions) |

Fichiers complémentaires : `api.py` (API FastAPI, documentation interactive sur `/docs`), `test_analytics.py` (13 tests automatiques), `try_analytics.py` (affiche les KPIs et les vérifie par des comptages indépendants), `requirements.txt` (dépendances Python).

## Requirements
- Ubuntu 24.04, Python 3.12, MongoDB Community 8.x sur localhost:27017

## Installation
1. git clone https://github.com/hananstudy/CampaignInsight.git
2. cd CampaignInsight
3. python3 -m venv venv
4. source venv/bin/activate
5. pip install -r requirements.txt

## Usage (dans cet ordre)
1. python generate_data.py       crée la base, les indexes et environ 87,800 events
2. python try_analytics.py       affiche les KPIs et les vérifie par des cross-checks
3. streamlit run dashboard.py    dashboard sur http://localhost:8501
4. uvicorn api:app --reload      (facultatif) documentation de l'API sur http://127.0.0.1:8000/docs
5. pytest -v                     13 tests automatiques (base de test séparée)

## Note sur les données de démonstration
Le dossier `data/` contient une copie des données utilisées pour les résultats du projet. La méthode recommandée pour recréer la base est `python generate_data.py` : elle recrée aussi la schema validation et les indexes, ce qu'un simple import JSON ne fait pas.