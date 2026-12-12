
'''generate_data.py
Creates the 4 collections (with validation rules), simulates marketing
events, inserts them into MongoDB, then creates the indexes.
Run with: python generate_data.py
'''

import random
from datetime import datetime, timedelta

from pymongo import ASCENDING

from config import CHANNELS, get_db


SEED = 42                     # same seed = same data on every run (reproducible)
N_USERS = 8000                # size of the pool of fake users
BATCH_SIZE = 10000            # documents sent to MongoDB per insert_many call


# ---------------------------------------------------------------------------
# 1) Campaigns: these exact documents are stored in the 'campaigns' collection
# ---------------------------------------------------------------------------

CAMPAIGNS = [
    {'_id': 'CMP001', 'name': 'Newsletter Rentrée', 'channel': 'email', 'budget': 600,
     'start_date': datetime(2026, 9, 1), 'end_date': datetime(2026, 9, 30)},
    {'_id': 'CMP002', 'name': 'Promo Black Friday Email', 'channel': 'email', 'budget': 800,
     'start_date': datetime(2026, 11, 1), 'end_date': datetime(2026, 11, 25)},
    {'_id': 'CMP003', 'name': 'Instagram Influenceurs', 'channel': 'social', 'budget': 1500,
     'start_date': datetime(2026, 9, 15), 'end_date': datetime(2026, 10, 31)},
    {'_id': 'CMP004', 'name': 'Facebook Retargeting', 'channel': 'social', 'budget': 1200,
     'start_date': datetime(2026, 10, 1), 'end_date': datetime(2026, 11, 25)},
    {'_id': 'CMP005', 'name': 'Google Display Automne', 'channel': 'web', 'budget': 2000,
     'start_date': datetime(2026, 9, 10), 'end_date': datetime(2026, 10, 31)},
    {'_id': 'CMP006', 'name': 'Web Retargeting', 'channel': 'web', 'budget': 1800,
     'start_date': datetime(2026, 10, 15), 'end_date': datetime(2026, 11, 25)},
]


# ---------------------------------------------------------------------------
# 2) Simulation parameters (NOT stored in MongoDB: they only drive the generator)
#   impressions = how many ads are shown
#   ctr         = probability that an impression becomes a click
#   conv_rate   = probability that a click becomes a conversion
#   avg_order   = average purchase amount
# ---------------------------------------------------------------------------

SIMULATION = {
    'CMP001': {'impressions': 6000, 'ctr': 0.035, 'conv_rate': 0.10, 'avg_order': 70},
    'CMP002': {'impressions': 8000, 'ctr': 0.045, 'conv_rate': 0.12, 'avg_order': 80},
    'CMP003': {'impressions': 15000, 'ctr': 0.020, 'conv_rate': 0.05, 'avg_order': 70},
    'CMP004': {'impressions': 12000, 'ctr': 0.025, 'conv_rate': 0.07, 'avg_order': 65},
    'CMP005': {'impressions': 25000, 'ctr': 0.010, 'conv_rate': 0.04, 'avg_order': 75},
    'CMP006': {'impressions': 20000, 'ctr': 0.014, 'conv_rate': 0.05, 'avg_order': 70},
}


# Relative number of ads shown at each hour of the day (index 0 = midnight).
# People are mostly online in the morning and in the evening.

HOUR_WEIGHTS = [1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 8, 7,
                6, 6, 6, 6, 6, 7, 8, 9, 9, 8, 5, 3]


# ---------------------------------------------------------------------------
# 3) Validation rules: MongoDB will REFUSE documents that break them
# ---------------------------------------------------------------------------

def event_schema(extra_props=None, extra_required=None):
    '''Common rules of the 3 event collections, plus the specific ones.'''
    props = {
        'campaign_id': {'bsonType': 'string'},
        'channel': {'enum': CHANNELS},
        'user_id': {'bsonType': 'string'},
        'timestamp': {'bsonType': 'date'},
    }
    props.update(extra_props or {})
    required = ['campaign_id', 'channel', 'user_id', 'timestamp'] + (extra_required or [])
    return {'bsonType': 'object', 'required': required, 'properties': props}


SCHEMAS = {
    'campaigns': {
        'bsonType': 'object',
        'required': ['name', 'channel', 'budget', 'start_date', 'end_date'],
        'properties': {
            'name': {'bsonType': 'string'},
            'channel': {'enum': CHANNELS},
            'budget': {'bsonType': ['int', 'double'], 'minimum': 0},
            'start_date': {'bsonType': 'date'},
            'end_date': {'bsonType': 'date'},
        },
    },
    'impressions': event_schema(),
    'clicks': event_schema(
        {'impression_id': {'bsonType': 'string'}},
        ['impression_id']
    ),
    'conversions': event_schema(
        {
            'click_id': {'bsonType': 'string'},
            'revenue': {'bsonType': ['int', 'double'], 'minimum': 0}
        },
        ['click_id', 'revenue']
    ),
}


def create_collections(db):
    '''Drop the old collections (so the script can be re-run) and create new ones.'''
    for name, schema in SCHEMAS.items():
        db.drop_collection(name)
        db.create_collection(name, validator={'$jsonSchema': schema})


def create_indexes(db):
    '''Indexes are created AFTER the bulk insert: building them once is faster.'''
    for name in ('impressions', 'clicks', 'conversions'):
        coll = db[name]

        # compound index: serves 'campaign X' and 'campaign X between date A and B'
        coll.create_index(
            [('campaign_id', ASCENDING), ('timestamp', ASCENDING)],
            name='campaign_time_idx'
        )

        # simple index: serves 'all campaigns between date A and B'
        coll.create_index([('timestamp', ASCENDING)], name='timestamp_idx')

    # follow a click back to its impression
    db.clicks.create_index('impression_id', name='impression_idx')

    # follow a conversion back to its click
    db.conversions.create_index('click_id', name='click_idx')


# ---------------------------------------------------------------------------
# 4) The simulation itself
# ---------------------------------------------------------------------------

def random_timestamp(start, end):
    '''A random moment between the first and last day (inclusive), busier at peak hours.'''
    n_days = (end - start).days + 1
    day = start + timedelta(days=random.randrange(n_days))
    hour = random.choices(range(24), weights=HOUR_WEIGHTS)[0]
    return day.replace(
        hour=hour,
        minute=random.randrange(60),
        second=random.randrange(60)
    )


def generate_events():
    '''Walk through the funnel for every ad shown. Returns 3 lists of documents.'''
    impressions, clicks, conversions = [], [], []
    imp_n = clk_n = cnv_n = 0   # counters used to build the ids

    for camp in CAMPAIGNS:
        sim = SIMULATION[camp['_id']]

        for _ in range(sim['impressions']):
            # --- step 1: an ad is shown (impression) ---
            imp_n += 1
            imp_id = f'IMP{imp_n:06d}'
            user_id = f'U{random.randint(1, N_USERS):05d}'
            ts = random_timestamp(camp['start_date'], camp['end_date'])

            impressions.append({
                '_id': imp_id,
                'campaign_id': camp['_id'],
                'channel': camp['channel'],
                'user_id': user_id,
                'timestamp': ts
            })

            # --- step 2: does the person click? (probability = ctr) ---
            if random.random() < sim['ctr']:
                clk_n += 1
                clk_id = f'CLK{clk_n:06d}'
                clk_ts = ts + timedelta(minutes=random.randint(1, 180))

                clicks.append({
                    '_id': clk_id,
                    'impression_id': imp_id,
                    'campaign_id': camp['_id'],
                    'channel': camp['channel'],
                    'user_id': user_id,
                    'timestamp': clk_ts
                })

                # --- step 3: does the person buy? (probability = conv_rate) ---
                if random.random() < sim['conv_rate']:
                    cnv_n += 1
                    revenue = round(random.uniform(0.6, 1.4) * sim['avg_order'], 2)
                    cnv_ts = clk_ts + timedelta(minutes=random.randint(5, 1440))

                    conversions.append({
                        '_id': f'CNV{cnv_n:06d}',
                        'click_id': clk_id,
                        'campaign_id': camp['_id'],
                        'channel': camp['channel'],
                        'user_id': user_id,
                        'revenue': revenue,
                        'timestamp': cnv_ts
                    })

    return impressions, clicks, conversions


def insert_in_batches(collection, docs):
    '''Insert many documents in chunks (faster and lighter than one by one).'''
    for i in range(0, len(docs), BATCH_SIZE):
        collection.insert_many(docs[i:i + BATCH_SIZE], ordered=False)


def main():
    random.seed(SEED)
    db = get_db()

    print('Connected to MongoDB, database:', db.name)

    create_collections(db)
    db.campaigns.insert_many(CAMPAIGNS)

    impressions, clicks, conversions = generate_events()

    insert_in_batches(db.impressions, impressions)
    insert_in_batches(db.clicks, clicks)
    insert_in_batches(db.conversions, conversions)

    create_indexes(db)

    total = len(impressions) + len(clicks) + len(conversions)

    print('campaigns   :', db.campaigns.count_documents({}))
    print('impressions :', len(impressions))
    print('clicks      :', len(clicks))
    print('conversions :', len(conversions))
    print('TOTAL EVENTS:', total)


if __name__ == '__main__':
    main()
