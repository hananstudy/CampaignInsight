# Aggregation queries - CampaignInsight

Ce document présente les aggregation pipelines MongoDB du projet. Ils sont exécutés par `analytics.py` (fonctions `campaign_performance`, `channel_performance`, `daily_trend`). Tous les blocs ci-dessous peuvent être copiés dans `mongosh` (base `campaigninsight`) et donnent les mêmes résultats que le dashboard.

**Principe :** la base de données fait le calcul lourd (compter ~87,800 events, grouper, diviser) et ne renvoie que quelques lignes. Pandas sert uniquement à afficher.

## 1. Filtre de période

Intervalle semi-ouvert `[start, end)` : la fin est le lendemain du dernier jour sélectionné à 00:00, donc le dernier jour est entièrement inclus.

```javascript
const flt = { timestamp: { $gte: ISODate('2026-09-01'), $lt: ISODate('2026-12-01') } };
```

## 2. Event stream : fusionner les 3 collections

Les impressions, clicks et conversions sont dans 3 collections. `$unionWith` les fusionne en un seul flux d'events, chacun marqué d'un champ `type`. `$literal` est nécessaire car, dans `$project`, les valeurs 0 et 1 signifient « cacher » et « montrer ». Le `$match` est répété dans chaque branche pour que MongoDB filtre tôt et utilise les indexes.

```javascript
const tag = (type, revenue) => ({ $project: {
  _id: 0, campaign_id: 1, channel: 1, timestamp: 1,
  type: { $literal: type }, revenue: revenue } });

const stream = [
  { $match: flt },
  tag('impression', { $literal: 0 }),
  { $unionWith: { coll: 'clicks',
      pipeline: [ { $match: flt }, tag('click', { $literal: 0 }) ] } },
  { $unionWith: { coll: 'conversions',
      pipeline: [ { $match: flt }, tag('conversion', '$revenue') ] } }
];
```

## 3. Protection contre la division par zéro

`$cond` vérifie le dénominateur avant `$divide`. Les rates renvoient 0 ; CPC, CPA et ROI renvoient `null` (un coût par click sans click est indéfini, pas nul).

```javascript
const safeDivide = (num, den, dflt) =>
  ({ $cond: [ { $eq: [den, 0] }, dflt, { $divide: [num, den] } ] });

const kpiStage = { $addFields: {
  ctr: safeDivide('$clicks', '$impressions', 0),
  conversion_rate: safeDivide('$conversions', '$clicks', 0),
  cpc: safeDivide('$budget', '$clicks', null),
  cpa: safeDivide('$budget', '$conversions', null),
  roi: safeDivide({ $subtract: ['$revenue', '$budget'] }, '$budget', null)
} };
```

## 4. KPIs par campaign

Étapes : `$group` compte chaque type d'event avec `$sum` + `$cond`, `$lookup` récupère le document de la campaign (nom, channel, budget), `$unwind` transforme le tableau en sous-document, `$project` aplatit les champs, puis `$addFields` calcule les KPIs et `$sort` classe par CTR.

```javascript
const campaignStages = stream.concat([
  { $group: { _id: '$campaign_id',
      impressions: { $sum: { $cond: [ { $eq: ['$type', 'impression'] }, 1, 0 ] } },
      clicks:      { $sum: { $cond: [ { $eq: ['$type', 'click'] }, 1, 0 ] } },
      conversions: { $sum: { $cond: [ { $eq: ['$type', 'conversion'] }, 1, 0 ] } },
      revenue:     { $sum: '$revenue' } } },
  { $lookup: { from: 'campaigns', localField: '_id', foreignField: '_id', as: 'campaign' } },
  { $unwind: '$campaign' },
  { $project: { _id: 0, campaign_id: '$_id', name: '$campaign.name',
      channel: '$campaign.channel', budget: '$campaign.budget',
      impressions: 1, clicks: 1, conversions: 1, revenue: 1 } }
]);

db.impressions.aggregate(campaignStages.concat([ kpiStage, { $sort: { ctr: -1 } } ]));
```

## 5. KPIs par channel

Un second `$group` additionne les lignes des campaigns par channel (budgets inclus), puis les ratios sont recalculés. On ne fait **jamais** la moyenne des ratios : les totaux sont des ratios de sommes.

```javascript
db.impressions.aggregate(campaignStages.concat([
  { $group: { _id: '$channel', campaigns: { $sum: 1 }, budget: { $sum: '$budget' },
      impressions: { $sum: '$impressions' }, clicks: { $sum: '$clicks' },
      conversions: { $sum: '$conversions' }, revenue: { $sum: '$revenue' } } },
  { $addFields: { channel: '$_id' } },
  { $project: { _id: 0 } },
  kpiStage,
  { $sort: { roi: -1 } }
]));
```

## 6. Daily trend

`$dateToString` transforme le timestamp en jour. Un event compte le jour où il a eu lieu.

```javascript
db.impressions.aggregate(stream.concat([
  { $group: { _id: { date: { $dateToString: { format: '%Y-%m-%d', date: '$timestamp' } },
                     channel: '$channel' },
      impressions: { $sum: { $cond: [ { $eq: ['$type', 'impression'] }, 1, 0 ] } },
      clicks:      { $sum: { $cond: [ { $eq: ['$type', 'click'] }, 1, 0 ] } },
      conversions: { $sum: { $cond: [ { $eq: ['$type', 'conversion'] }, 1, 0 ] } },
      revenue:     { $sum: '$revenue' } } },
  { $addFields: { date: '$_id.date', channel: '$_id.channel' } },
  { $project: { _id: 0 } },
  { $addFields: { ctr: safeDivide('$clicks', '$impressions', 0),
                  conversion_rate: safeDivide('$conversions', '$clicks', 0) } },
  { $sort: { date: 1, channel: 1 } }
]));
```

## 7. Effet des indexes

Les indexes `campaign_time_idx` (`campaign_id` + `timestamp`) et `timestamp_idx` permettent à MongoDB de lire seulement les events de la période (plan `IXSCAN`) au lieu de parcourir toute la collection (`COLLSCAN`). Pour le vérifier :

```javascript
db.impressions.find({ timestamp: { $gte: ISODate('2026-09-01'), $lt: ISODate('2026-09-08') } })
  .explain('executionStats')
```