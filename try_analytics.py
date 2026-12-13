
"""
try_analytics.py - runs the analytics functions and cross-checks them.
"""

from datetime import date

import pandas as pd

import analytics
from config import get_db


# Display settings for Pandas
pd.set_option('display.width', 220)
pd.set_option('display.max_columns', None)


# Connect to MongoDB
db = get_db()

# Select the reporting period
start, end = analytics.day_range(
    date(2026, 9, 1),
    date(2026, 11, 30)
)


# 1. Campaign performance
print('=== Campaign performance ===')

campaigns = analytics.campaign_performance(db, start, end)

print(campaigns.round(4))


# 2. Channel performance
print('\n=== Channel performance ===')

channels = analytics.channel_performance(db, start, end)

print(channels.round(4))


# 3. Daily trend
print('\n=== Daily trend (first 6 rows) ===')

print(analytics.daily_trend(db, start, end).head(6))


# 4. Global KPIs
print('\n=== Global KPIs ===')

print(analytics.kpi_summary(campaigns))


# ---------------------------------------------------------------------------
# Cross-check: the pipelines must agree with simple, independent counts
# ---------------------------------------------------------------------------

print('\n=== Cross-check ===')

counts = analytics.count_events(db)

assert int(campaigns['impressions'].sum()) == counts['impressions'], \
    'impressions differ'

assert int(campaigns['clicks'].sum()) == counts['clicks'], \
    'clicks differ'

assert int(campaigns['conversions'].sum()) == counts['conversions'], \
    'conversions differ'


# Check impressions campaign by campaign
for _, row in campaigns.iterrows():
    n = db.impressions.count_documents({
        'campaign_id': row['campaign_id']
    })

    assert n == row['impressions'], \
        'impressions differ for ' + row['campaign_id']


# Independently calculate total revenue using Python
revenue_python = sum(
    doc['revenue']
    for doc in db.conversions.find({}, {'revenue': 1})
)

assert abs(revenue_python - campaigns['revenue'].sum()) < 0.01, \
    'revenue differs'


print('All cross-checks passed: the pipelines agree with independent counts.')
