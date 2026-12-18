'''test_analytics.py
Automatic tests of the analytics layer.
Uses a SEPARATE test database with tiny, hand-made data whose KPIs we know in advance.
Run with: pytest -v
'''
from datetime import date, datetime
import pandas as pd
import pytest
from pymongo import MongoClient

import analytics

T = datetime(2026, 10, 1, 12, 0)
DAY = analytics.day_range(date(2026, 10, 1), date(2026, 10, 1))
OTHER_DAY = analytics.day_range(date(2026, 10, 5), date(2026, 10, 6))


def make_event(prefix, i, campaign, channel, **extra):
    '''Builds one event document.'''
    doc = {
        '_id': f'{prefix}{i}',
        'campaign_id': campaign,
        'channel': channel,
        'user_id': 'U1',
        'timestamp': T,
    }
    doc.update(extra)
    return doc


@pytest.fixture
def db():
    '''Builds a tiny database before each test and deletes it afterwards.'''
    client = MongoClient('mongodb://localhost:27017', serverSelectionTimeoutMS=3000)
    client.drop_database('campaigninsight_test')
    database = client['campaigninsight_test']

    database.campaigns.insert_many([
        {
            '_id': 'A',
            'name': 'Camp A',
            'channel': 'email',
            'budget': 100,
            'start_date': T,
            'end_date': T,
        },
        {
            '_id': 'B',
            'name': 'Camp B',
            'channel': 'web',
            'budget': 200,
            'start_date': T,
            'end_date': T,
        },
    ])

    # Campaign A: 10 impressions, 2 clicks, 1 conversion of 50
    database.impressions.insert_many([make_event('IA', i, 'A', 'email') for i in range(10)])
    database.clicks.insert_many(
        [make_event('CA', i, 'A', 'email', impression_id=f'IA{i}') for i in range(2)]
    )
    database.conversions.insert_one(
        make_event('VA', 0, 'A', 'email', click_id='CA0', revenue=50.0)
    )

    # Campaign B: 5 impressions, nothing else (division by zero cases)
    database.impressions.insert_many([make_event('IB', i, 'B', 'web') for i in range(5)])

    yield database

    client.drop_database('campaigninsight_test')
    client.close()


def row_of(df, campaign_id):
    return df[df['campaign_id'] == campaign_id].iloc[0]


def test_counts_and_rates(db):
    a = row_of(analytics.campaign_performance(db, *DAY), 'A')
    assert (a['impressions'], a['clicks'], a['conversions']) == (10, 2, 1)
    assert a['ctr'] == pytest.approx(0.2)              # 2/10
    assert a['conversion_rate'] == pytest.approx(0.5)  # 1/2


def test_costs_and_roi(db):
    a = row_of(analytics.campaign_performance(db, *DAY), 'A')
    assert a['revenue'] == pytest.approx(50.0)
    assert a['cpc'] == pytest.approx(50.0)             # 100/2
    assert a['cpa'] == pytest.approx(100.0)            # 100/1
    assert a['roi'] == pytest.approx(-0.5)             # (50 - 100) / 100


def test_division_by_zero_is_safe(db):
    b = row_of(analytics.campaign_performance(db, *DAY), 'B')
    assert b['ctr'] == 0
    assert b['conversion_rate'] == 0
    assert pd.isna(b['cpc'])                           # undefined, not zero
    assert pd.isna(b['cpa'])
    assert b['roi'] == pytest.approx(-1.0)             # (0 - 200) / 200


def test_time_filter_excludes_events(db):
    assert analytics.campaign_performance(db, *OTHER_DAY).empty


def test_campaign_filter(db):
    df = analytics.campaign_performance(db, *DAY, campaign_ids=['A'])
    assert list(df['campaign_id']) == ['A']


def test_channel_filter(db):
    df = analytics.campaign_performance(db, *DAY, channels=['web'])
    assert list(df['channel']) == ['web']


def test_channel_aggregation(db):
    df = analytics.channel_performance(db, *DAY)
    email = df[df['channel'] == 'email'].iloc[0]
    assert email['campaigns'] == 1
    assert email['impressions'] == 10
    assert email['ctr'] == pytest.approx(0.2)


def test_kpi_summary_is_ratio_of_sums():
    df = pd.DataFrame({
        'impressions': [1000, 10],
        'clicks': [10, 5],
        'conversions': [1, 1],
        'revenue': [50.0, 50.0],
        'budget': [100.0, 100.0],
    })
    summary = analytics.kpi_summary(df)
    assert summary['ctr'] == pytest.approx(15 / 1010)          # ratio of sums
    assert summary['ctr'] != pytest.approx((0.01 + 0.5) / 2)  # NOT the average of ratios


def test_kpi_summary_of_empty_dataframe():
    summary = analytics.kpi_summary(pd.DataFrame(columns=analytics.CAMPAIGN_COLUMNS))
    assert summary['ctr'] == 0
    assert summary['cpc'] is None


def test_daily_trend(db):
    df = analytics.daily_trend(db, *DAY)
    assert set(df['channel']) == {'email', 'web'}
    assert df['date'].iloc[0] == '2026-10-01'


def test_date_bounds(db):
    assert analytics.date_bounds(db) == (date(2026, 10, 1), date(2026, 10, 1))


def test_safe_ratio():
    assert analytics.safe_ratio(1, 0) == 0
    assert analytics.safe_ratio(1, 0, None) is None
    assert analytics.safe_ratio(1, 4) == 0.25


def test_day_range_includes_whole_last_day():
    start, end = analytics.day_range(date(2026, 10, 1), date(2026, 10, 3))
    assert start == datetime(2026, 10, 1)
    assert end == datetime(2026, 10, 4)