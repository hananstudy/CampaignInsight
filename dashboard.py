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
#
# 7) Insights: who wins?
#
def best_row(df, column):
    '''Row with the highest value in the column, ignoring missing values (or None).'''
    valid = df.dropna(subset=[column])
    if valid.empty:
        return None
    return valid.loc[valid[column].idxmax()]


def insight(box, title, row, label_col, value_col):
    if row is None:
        box.info(f'{title}: not enough data')
        return
    label = row[label_col]
    value = row[value_col]
    box.success(f'**{title}**\n\n{label}\n\n{fmt_pct(value)}')


st.subheader(':bulb: Insights')
i1, i2, i3, i4 = st.columns(4)
insight(i1, 'Best campaign by CTR', best_row(campaign_df, 'ctr'), 'name', 'ctr')
insight(i2, 'Best campaign by conversion rate', best_row(campaign_df, 'conversion_rate'), 'name', 'conversion_rate')
insight(i3, 'Best campaign by ROI', best_row(campaign_df, 'roi'), 'name', 'roi')
insight(i4, 'Most profitable channel (ROI)', best_row(channel_df, 'roi'), 'channel', 'roi')

st.caption(
    'Rates based on a small number of clicks can be misleading: always read them '
    'together with the click and conversion counts of the table above.'
)


#
# 8) Campaign comparison
#
st.subheader('Campaign comparison')
left, right = st.columns(2)

fig_ctr = px.bar(
    campaign_df.sort_values('ctr'),
    x='ctr',
    y='name',
    color='channel',
    orientation='h',
    text_auto='.2%',
    title='CTR by campaign',
    color_discrete_map=CHANNEL_COLORS,
)
fig_ctr.update_xaxes(tickformat='.1%', title='CTR')
fig_ctr.update_yaxes(title='')
left.plotly_chart(fig_ctr, use_container_width=True)

fig_conv = px.bar(
    campaign_df.sort_values('conversion_rate'),
    x='conversion_rate',
    y='name',
    color='channel',
    orientation='h',
    text_auto='.2%',
    title='Conversion rate by campaign',
    color_discrete_map=CHANNEL_COLORS,
)
fig_conv.update_xaxes(tickformat='.0%', title='Conversion rate')
fig_conv.update_yaxes(title='')
right.plotly_chart(fig_conv, use_container_width=True)

fig_roi = px.bar(
    campaign_df.dropna(subset=['roi']).sort_values('roi'),
    x='roi',
    y='name',
    color='channel',
    orientation='h',
    text_auto='.0%',
    title='ROI by campaign (above 0% = profitable)',
    color_discrete_map=CHANNEL_COLORS,
)
fig_roi.update_xaxes(tickformat='.0%', title='ROI')
fig_roi.update_yaxes(title='')
st.plotly_chart(fig_roi, use_container_width=True)


#
# 9) Channel comparison
#
st.subheader('Channel comparison')
tab_rates, tab_money, tab_table = st.tabs(['Rates', 'Budget vs revenue', 'Table'])

with tab_rates:
    rates = channel_df.melt(
        id_vars='channel',
        value_vars=['ctr', 'conversion_rate'],
        var_name='KPI',
        value_name='value',
    )
    rates['KPI'] = rates['KPI'].map({'ctr': 'CTR', 'conversion_rate': 'Conversion rate'})
    fig_rates = px.bar(rates, x='channel', y='value', color='KPI', barmode='group', text_auto='.2%')
    fig_rates.update_yaxes(tickformat='.0%', title='')
    fig_rates.update_xaxes(title='')
    st.plotly_chart(fig_rates, use_container_width=True)

with tab_money:
    money = channel_df.melt(
        id_vars='channel',
        value_vars=['budget', 'revenue'],
        var_name='Item',
        value_name='amount',
    )
    fig_money = px.bar(money, x='channel', y='amount', color='Item', barmode='group', text_auto=',.0f')
    fig_money.update_yaxes(title=CURRENCY)
    fig_money.update_xaxes(title='')
    st.plotly_chart(fig_money, use_container_width=True)

with tab_table:
    show_kpi_table(channel_df)


#
# 10) Conversion funnel
#
st.subheader('Conversion funnel')
fig_funnel = go.Figure(
    go.Funnel(
        y=['Impressions', 'Clicks', 'Conversions'],
        x=[imp, clk, cnv],
        textinfo='value+percent previous',
    )
)
st.plotly_chart(fig_funnel, use_container_width=True)
st.caption(
    'Each bar shows how many people reach that step and the percentage kept '
    'compared with the previous step (CTR, then conversion rate).'
)


#
# 11) Daily trend
#
st.subheader('Daily trend by channel')
metric = st.selectbox(
    'Metric',
    ['impressions', 'clicks', 'conversions', 'revenue', 'ctr', 'conversion_rate'],
    format_func=lambda m: m.replace('_', ' ').title(),
)
trend = daily_df.copy()
trend['date'] = pd.to_datetime(trend['date'])
fig_trend = px.line(trend, x='date', y=metric, color='channel', color_discrete_map=CHANNEL_COLORS)
if metric in ('ctr', 'conversion_rate'):
    fig_trend.update_yaxes(tickformat='.1%')
fig_trend.update_xaxes(title='')
fig_trend.update_yaxes(title=metric.replace('_', ' ').title())
st.plotly_chart(fig_trend, use_container_width=True)


#
# 12) Definitions of the KPIs
#
with st.expander('How are the KPIs computed?'):
    st.markdown(
        '- **CTR** = clicks / impressions\n'
        '- **Conversion rate** = conversions / clicks\n'
        '- **CPC** = budget / clicks\n'
        '- **CPA** = budget / conversions\n'
        '- **ROI** = (revenue - budget) / budget\n\n'
        'Totals are always ratios of sums (total clicks / total impressions), '
        'never averages of the rows\' own ratios. A division by zero gives 0 for '
        'rates and n/a for costs and ROI.'
    )