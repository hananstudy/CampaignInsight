
"""
api.py - optional web API on top of analytics.py.
Run with: uvicorn api:app --reload
Then open: http://127.0.0.1:8000/docs
"""

from datetime import date
from typing import List, Optional

from fastapi import FastAPI, Query
from fastapi.responses import Response

import analytics
from config import get_db


app = FastAPI(title='CampaignInsight Analytics API', version='1.0')
db = get_db()


def _json(df):
    """DataFrame -> JSON text (NaN becomes null, dates become ISO text)."""
    return Response(
        content=df.to_json(orient='records', date_format='iso'),
        media_type='application/json'
    )


@app.get('/health')
def health():
    return {'status': 'ok', 'events': analytics.count_events(db)}


@app.get('/campaigns')
def campaigns():
    return _json(analytics.list_campaigns(db))


@app.get('/kpis/campaigns')
def kpis_campaigns(
    start: date,
    end: date,
    channels: Optional[List[str]] = Query(None)
):
    s, e = analytics.day_range(start, end)
    return _json(
        analytics.campaign_performance(db, s, e, channels=channels)
    )


@app.get('/kpis/channels')
def kpis_channels(
    start: date,
    end: date,
    channels: Optional[List[str]] = Query(None)
):
    s, e = analytics.day_range(start, end)
    return _json(
        analytics.channel_performance(db, s, e, channels=channels)
    )


@app.get('/kpis/daily')
def kpis_daily(
    start: date,
    end: date,
    channels: Optional[List[str]] = Query(None)
):
    s, e = analytics.day_range(start, end)
    return _json(
        analytics.daily_trend(db, s, e, channels=channels)
    )
