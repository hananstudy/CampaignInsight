'''dashboard.py
CampaignInsight dashboard (Streamlit).
Run with: streamlit run dashboard.py
'''
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import analytics
from config import get_db

st.set_page_config(page_title='CampaignInsight', page_icon=':bar_chart:', layout='wide')

CURRENCY = '€'
CHANNEL_COLORS = {'email': '#2E86AB', 'social': '#E4572E', 'web': '#76B041'}


#
# 1) Connection and cached data loaders
#
@st.cache_resource
def get_database():
    '''One MongoDB connection, created once and shared by all reruns.'''
    return get_db()


try:
    db = get_database()
except Exception as error:
    st.error(f'Cannot connect to MongoDB. Is the MongoDB service running? ({error})')
    st.stop()


@st.cache_data(ttl=300)
def load_campaigns():
    return analytics.list_campaigns(get_database())


@st.cache_data(ttl=300)
def load_bounds():
    return analytics.date_bounds(get_database())


@st.cache_data(ttl=300)
def load_campaign_kpis(start, end, campaign_ids):
    return analytics.campaign_performance(get_database(), start, end, campaign_ids)


@st.cache_data(ttl=300)
def load_channel_kpis(start, end, campaign_ids):
    return analytics.channel_performance(get_database(), start, end, campaign_ids)


@st.cache_data(ttl=300)
def load_daily(start, end, campaign_ids):
    return analytics.daily_trend(get_database(), start, end, campaign_ids)


#
# 2) Display helpers
#
def fmt_pct(value):
    return 'n/a' if pd.isna(value) else f'{value:.2%}'


def fmt_money(value):
    return 'n/a' if pd.isna(value) else f'{value:,.2f} {CURRENCY}'


COLUMN_CONFIG = {
    'campaign_id': st.column_config.TextColumn('ID'),
    'name': st.column_config.TextColumn('Campaign'),
    'channel': st.column_config.TextColumn('Channel'),
    'campaigns': st.column_config.NumberColumn('Campaigns', format='%d'),
    'budget': st.column_config.NumberColumn(f'Budget ({CURRENCY})', format='%.0f'),
    'impressions': st.column_config.NumberColumn('Impressions', format='%d'),
    'clicks': st.column_config.NumberColumn('Clicks', format='%d'),
    'conversions': st.column_config.NumberColumn('Conversions', format='%d'),
    'revenue': st.column_config.NumberColumn(f'Revenue ({CURRENCY})', format='%.0f'),
    'ctr': st.column_config.NumberColumn('CTR', format='%.2f%%'),
    'conversion_rate': st.column_config.NumberColumn('Conv. rate', format='%.2f%%'),
    'cpc': st.column_config.NumberColumn(f'CPC ({CURRENCY})', format='%.2f'),
    'cpa': st.column_config.NumberColumn(f'CPA ({CURRENCY})', format='%.2f'),
    'roi': st.column_config.NumberColumn('ROI', format='%.0f%%'),
}


def show_kpi_table(df):
    '''Display a KPI DataFrame with readable formats (ratios shown as percentages).'''
    table = df.copy()
    for col in ('ctr', 'conversion_rate', 'roi'):
        table[col] = table[col] * 100
    config = {k: v for k, v in COLUMN_CONFIG.items() if k in table.columns}
    st.dataframe(table, hide_index=True, use_container_width=True, column_config=config)


#
# 3) Page header and sidebar filters
#
st.title(':bar_chart: CampaignInsight')
st.caption('Performance of marketing campaigns across email, social media and web ads')

bounds = load_bounds()
if bounds is None:
    st.warning('The database is empty. Run `python generate_data.py` first.')
    st.stop()

min_day, max_day = bounds
campaigns_df = load_campaigns()

st.sidebar.header('Filters')
period = st.sidebar.date_input(
    'Period',
    value=(min_day, max_day),
    min_value=min_day,
    max_value=max_day,
)
if not (isinstance(period, (tuple, list)) and len(period) == 2):
    st.info('Pick an end date in the sidebar to continue.')
    st.stop()

start_day, end_day = period

all_channels = sorted(campaigns_df['channel'].unique())
channels = st.sidebar.multiselect('Channels', all_channels, default=all_channels)

available = campaigns_df[campaigns_df['channel'].isin(channels)]
names = st.sidebar.multiselect(
    'Campaigns',
    list(available['name']),
    default=list(available['name']),
)
selected_ids = tuple(available.loc[available['name'].isin(names), 'campaign_id'])

st.sidebar.caption(
    'Cost KPIs (CPC, CPA, ROI) use the full campaign budget, so they are '
    'most meaningful when the period covers whole campaigns.'
)

if not selected_ids:
    st.warning('Select at least one channel and one campaign.')
    st.stop()


#
# 4) Load the data for the current selection
#
start, end = analytics.day_range(start_day, end_day)
campaign_df = load_campaign_kpis(start, end, selected_ids)
if campaign_df.empty:
    st.warning('No events for this selection. Try a wider period.')
    st.stop()

channel_df = load_channel_kpis(start, end, selected_ids)
daily_df = load_daily(start, end, selected_ids)
totals = analytics.kpi_summary(campaign_df)


#
# 5) KPI cards
#
st.subheader('Key figures')
imp, clk, cnv = totals['impressions'], totals['clicks'], totals['conversions']

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric('Impressions', f'{imp:,}')
c2.metric('Clicks', f'{clk:,}')
c3.metric('Conversions', f'{cnv:,}')
c4.metric('CTR', fmt_pct(totals['ctr']))
c5.metric('Conversion rate', fmt_pct(totals['conversion_rate']))

d1, d2, d3, d4, d5 = st.columns(5)
d1.metric('Revenue', fmt_money(totals['revenue']))
d2.metric('Budget', fmt_money(totals['budget']))
d3.metric('Cost per click', fmt_money(totals['cpc']))
d4.metric('Cost per acquisition', fmt_money(totals['cpa']))
d5.metric('ROI', fmt_pct(totals['roi']))


#
# 6) Campaign ranking table
#
st.subheader('Campaign ranking')
st.caption('Sorted by CTR. Click a column header to sort by another KPI.')
show_kpi_table(campaign_df)

# ===== Day 7 additions go below this line =====