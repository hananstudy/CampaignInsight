
"""
analytics.py - the ANALYTICS LAYER.
Builds the MongoDB aggregation pipelines, runs them and returns Pandas DataFrames.
Every function receives the database object (db) and a time range [start, end).
"""

from datetime import datetime, time, timedelta

import pandas as pd


# ===========================================================================
# 1) Small helpers (pure Python)
# ===========================================================================

def day_range(start_day, end_day):
    """
    Turn two calendar days (date objects) into a half-open range [start, end).
    end = the day AFTER end_day at 00:00, so the whole last day is included.
    """
    start = datetime.combine(start_day, time.min)
    end = datetime.combine(end_day, time.min) + timedelta(days=1)
    return start, end


def safe_ratio(numerator, denominator, default=0):
    """
    Python twin of the MongoDB protection against division by zero.
    """
    if not denominator:
        return default
    return numerator / denominator


# ===========================================================================
# 2) Building blocks of the pipelines (MongoDB side)
# ===========================================================================

def _safe_divide(numerator, denominator, default=0):
    """
    MongoDB expression: denominator == 0 ? default : numerator / denominator
    """
    return {
        '$cond': [
            {'$eq': [denominator, 0]},
            default,
            {'$divide': [numerator, denominator]}
        ]
    }


# Accumulators of the $group stages. 'type' is the tag added by _tag() below.
COUNT_FIELDS = {
    'impressions': {
        '$sum': {'$cond': [{'$eq': ['$type', 'impression']}, 1, 0]}
    },
    'clicks': {
        '$sum': {'$cond': [{'$eq': ['$type', 'click']}, 1, 0]}
    },
    'conversions': {
        '$sum': {'$cond': [{'$eq': ['$type', 'conversion']}, 1, 0]}
    },
    'revenue': {'$sum': '$revenue'},
}


def _event_filter(start, end, campaign_ids=None, channels=None):
    """
    The $match condition: time range [start, end)
    plus optional campaign/channel filters.
    """
    flt = {'timestamp': {'$gte': start, '$lt': end}}

    if campaign_ids:
        flt['campaign_id'] = {'$in': list(campaign_ids)}

    if channels:
        flt['channel'] = {'$in': list(channels)}

    return flt


def _tag(event_type, revenue):
    """
    Keep useful fields and add a constant field telling the type of event.
    $literal is needed because in $project the numbers 0/1 mean hide/show.
    """
    return {
        '$project': {
            '_id': 0,
            'campaign_id': 1,
            'channel': 1,
            'timestamp': 1,
            'type': {'$literal': event_type},
            'revenue': revenue
        }
    }


def _event_stream(flt):
    """
    Stages that merge impressions + clicks + conversions
    into ONE stream of tagged events.

    The pipeline must be run on the 'impressions' collection.
    """
    return [
        {'$match': flt},
        _tag('impression', {'$literal': 0}),

        {
            '$unionWith': {
                'coll': 'clicks',
                'pipeline': [
                    {'$match': flt},
                    _tag('click', {'$literal': 0})
                ]
            }
        },

        {
            '$unionWith': {
                'coll': 'conversions',
                'pipeline': [
                    {'$match': flt},
                    _tag('conversion', '$revenue')
                ]
            }
        },
    ]


def _campaign_stages(flt):
    """
    One row per campaign: counts + revenue,
    enriched with name/channel/budget using $lookup.
    """
    return _event_stream(flt) + [
        {'$group': {'_id': '$campaign_id', **COUNT_FIELDS}},

        {
            '$lookup': {
                'from': 'campaigns',
                'localField': '_id',
                'foreignField': '_id',
                'as': 'campaign'
            }
        },

        {'$unwind': '$campaign'},

        {
            '$project': {
                '_id': 0,
                'campaign_id': '$_id',
                'name': '$campaign.name',
                'channel': '$campaign.channel',
                'budget': '$campaign.budget',
                'impressions': 1,
                'clicks': 1,
                'conversions': 1,
                'revenue': 1,
            }
        },
    ]


def _kpi_stage():
    """
    Adds all the KPIs.
    Rates default to 0; costs and ROI default to null
    (a cost per click with zero clicks is undefined, not zero).
    """
    return {
        '$addFields': {
            'ctr': _safe_divide('$clicks', '$impressions'),
            'conversion_rate': _safe_divide('$conversions', '$clicks'),
            'cpc': _safe_divide('$budget', '$clicks', default=None),
            'cpa': _safe_divide('$budget', '$conversions', default=None),
            'roi': _safe_divide(
                {'$subtract': ['$revenue', '$budget']},
                '$budget',
                default=None
            ),
        }
    }


# ===========================================================================
# 3) Conversion of the results into DataFrames
# ===========================================================================

CAMPAIGN_COLUMNS = [
    'campaign_id', 'name', 'channel', 'budget',
    'impressions', 'clicks', 'conversions', 'revenue',
    'ctr', 'conversion_rate', 'cpc', 'cpa', 'roi'
]

CHANNEL_COLUMNS = [
    'channel', 'campaigns', 'budget',
    'impressions', 'clicks', 'conversions', 'revenue',
    'ctr', 'conversion_rate', 'cpc', 'cpa', 'roi'
]

DAILY_COLUMNS = [
    'date', 'channel', 'impressions', 'clicks',
    'conversions', 'revenue', 'ctr', 'conversion_rate'
]

TEXT_COLUMNS = {'campaign_id', 'name', 'channel', 'date'}


def _to_df(rows, columns):
    """
    List of dicts -> DataFrame with fixed columns.
    Also works when there are no rows.
    """
    df = pd.DataFrame(rows)

    if df.empty:
        return pd.DataFrame(columns=columns)

    df = df[columns].copy()

    for col in columns:
        if col not in TEXT_COLUMNS:
            df[col] = pd.to_numeric(df[col], errors='coerce')

    return df


# ===========================================================================
# 4) PUBLIC FUNCTIONS (what the dashboard and the API call)
# ===========================================================================

def campaign_performance(db, start, end, campaign_ids=None, channels=None):
    """
    KPIs of every campaign, sorted by CTR (best first).
    """
    flt = _event_filter(start, end, campaign_ids, channels)

    pipeline = (
        _campaign_stages(flt)
        + [_kpi_stage(), {'$sort': {'ctr': -1}}]
    )

    return _to_df(
        list(db.impressions.aggregate(pipeline)),
        CAMPAIGN_COLUMNS
    )


def channel_performance(db, start, end, campaign_ids=None, channels=None):
    """
    KPIs of every channel, sorted by ROI (best first).
    Built on top of the per-campaign rows:
    a second $group sums them by channel.
    """
    flt = _event_filter(start, end, campaign_ids, channels)

    pipeline = _campaign_stages(flt) + [
        {
            '$group': {
                '_id': '$channel',
                'campaigns': {'$sum': 1},
                'budget': {'$sum': '$budget'},
                'impressions': {'$sum': '$impressions'},
                'clicks': {'$sum': '$clicks'},
                'conversions': {'$sum': '$conversions'},
                'revenue': {'$sum': '$revenue'},
            }
        },

        {'$addFields': {'channel': '$_id'}},

        {'$project': {'_id': 0}},

        _kpi_stage(),

        {'$sort': {'roi': -1}},
    ]

    return _to_df(
        list(db.impressions.aggregate(pipeline)),
        CHANNEL_COLUMNS
    )


def daily_trend(db, start, end, campaign_ids=None, channels=None):
    """
    One row per (day, channel).
    An event counts on the day it happened.
    """
    flt = _event_filter(start, end, campaign_ids, channels)

    pipeline = _event_stream(flt) + [
        {
            '$group': {
                '_id': {
                    'date': {
                        '$dateToString': {
                            'format': '%Y-%m-%d',
                            'date': '$timestamp'
                        }
                    },
                    'channel': '$channel'
                },
                **COUNT_FIELDS,
            }
        },

        {
            '$addFields': {
                'date': '$_id.date',
                'channel': '$_id.channel'
            }
        },

        {'$project': {'_id': 0}},

        {
            '$addFields': {
                'ctr': _safe_divide('$clicks', '$impressions'),
                'conversion_rate': _safe_divide('$conversions', '$clicks'),
            }
        },

        {'$sort': {'date': 1, 'channel': 1}},
    ]

    return _to_df(
        list(db.impressions.aggregate(pipeline)),
        DAILY_COLUMNS
    )


def list_campaigns(db):
    """
    The campaigns collection as a DataFrame
    (used to fill the dashboard filters).
    """
    rows = list(db.campaigns.find().sort('_id', 1))

    return pd.DataFrame(rows).rename(
        columns={'_id': 'campaign_id'}
    )


def date_bounds(db):
    """
    First and last day of all events,
    or None if the database is empty.

    Uses the indexes on timestamp.
    """
    lows, highs = [], []

    for name in ('impressions', 'clicks', 'conversions'):
        first = db[name].find_one(
            sort=[('timestamp', 1)],
            projection={'timestamp': 1}
        )

        last = db[name].find_one(
            sort=[('timestamp', -1)],
            projection={'timestamp': 1}
        )

        if first and last:
            lows.append(first['timestamp'])
            highs.append(last['timestamp'])

    if not lows:
        return None

    return min(lows).date(), max(highs).date()


def count_events(db):
    """
    Number of documents in each event collection.
    """
    return {
        name: db[name].count_documents({})
        for name in ('impressions', 'clicks', 'conversions')
    }


def kpi_summary(df):
    """
    Global KPIs from a campaign DataFrame.

    IMPORTANT: ratio of SUMS (total clicks / total impressions),
    never the average of the rows' own ratios.
    """
    impressions = int(df['impressions'].sum())
    clicks = int(df['clicks'].sum())
    conversions = int(df['conversions'].sum())
    revenue = float(df['revenue'].sum())
    budget = float(df['budget'].sum())

    return {
        'impressions': impressions,
        'clicks': clicks,
        'conversions': conversions,
        'revenue': revenue,
        'budget': budget,
        'ctr': safe_ratio(clicks, impressions),
        'conversion_rate': safe_ratio(conversions, clicks),
        'cpc': safe_ratio(budget, clicks, None),
        'cpa': safe_ratio(budget, conversions, None),
        'roi': safe_ratio(revenue - budget, budget, None),
    }
