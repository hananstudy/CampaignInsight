# KPI documentation - CampaignInsight

## 1. Events

| Event | Collection | Signification |
|---|---|---|
| Impression | impressions | Une publicité affichée à un utilisateur |
| Click | clicks | Un utilisateur a cliqué sur une publicité. Lié à son impression par impression_id |
| Conversion | conversions | Un utilisateur a acheté après un click. Lié à son click par click_id. Possède un revenue |

Chaque event possède campaign_id, channel, user_id et un timestamp (type Date de MongoDB, UTC).

Les campaigns sont stockées dans une quatrième collection, `campaigns` (6 campaigns, 3 channels, avec leur budget).

Période simulée : du 2026-09-01 au 2026-11-30. Volume généré (seed 42) : 86,000 impressions, 1,660 clicks, 117 conversions = **87,777 events** (les 6 documents de campaigns ne sont pas comptés comme des events).

## 2. Indicators

### CTR - Click-Through Rate
- Formule : clicks / impressions
- Signification : mesure à quel point la publicité est attractive
- MongoDB : `{ $cond: [ { $eq: ['$impressions', 0] }, 0, { $divide: ['$clicks', '$impressions'] } ] }`
- Exemple (CMP002) : 340 clicks / 8,000 impressions = 4.25 %
- Division par zéro : 0 s'il n'y a aucune impression

### Conversion rate
- Formule : conversions / clicks
- Signification : mesure à quel point l'offre convainc les personnes qui ont déjà cliqué
- Exemple (CMP002) : 39 conversions / 340 clicks = 11.5 %
- Division par zéro : 0 s'il n'y a aucun click

### Revenue
- Formule : somme des revenue des conversions. MongoDB : `{ $sum: '$revenue' }`
- Exemple (CMP002) : 3,007.87 EUR

### CPC - Cost Per Click
- Formule : budget / clicks
- Exemple (CMP002) : 800 EUR / 340 = 2.35 EUR
- Division par zéro : null

### CPA - Cost Per Acquisition
- Formule : budget / conversions
- Exemple (CMP002) : 800 EUR / 39 = 20.51 EUR
- Division par zéro : null

### ROI - Return On Investment
- Formule : (revenue - budget) / budget
- Signification : au-dessus de 0 %, la campaign gagne de l'argent ; en dessous de 0 %, elle en perd
- Exemple (CMP002) : (3,008 - 800) / 800 = +276 %
- Division par zéro : null quand le budget vaut 0

## 3. Computation rules
1. L'agrégation est faite dans MongoDB : `$unionWith` fusionne les 3 collections d'events, `$group` compte avec `$sum` + `$cond`, `$lookup` apporte le budget, `$addFields` calcule les ratios.
2. Les totaux (toutes les campaigns, un channel) sont des RATIOS DE SOMMES, jamais la moyenne des ratios.
3. Filtre de période : intervalle semi-ouvert [start, end). La fin est le lendemain du dernier jour sélectionné à 00:00. Un event compte le jour où il a eu lieu.
4. Division par zéro : les rates renvoient 0 ; CPC, CPA et ROI renvoient null (affiché n/a).

## 4. Results (période complète, du 2026-09-01 au 2026-11-30)

### Global
| Impressions | Clicks | Conversions | Revenue | Budget | CTR | Conversion rate | CPC | CPA | ROI |
|---|---|---|---|---|---|---|---|---|---|
| 86,000 | 1,660 | 117 | 8,574.66 EUR | 7,900 EUR | 1.93 % | 7.05 % | 4.76 EUR | 67.52 EUR | +8.5 % |

### By channel
| Channel | Campaigns | Budget | Impressions | Clicks | Conversions | Revenue | CTR | Conversion rate | CPC | CPA | ROI |
|---|---|---|---|---|---|---|---|---|---|---|---|
| email | 2 | 1,400 | 14,000 | 542 | 57 | 4,240.45 | 3.87 % | 10.52 % | 2.58 | 24.56 | +202.9 % |
| social | 2 | 2,700 | 27,000 | 609 | 37 | 2,494.83 | 2.26 % | 6.08 % | 4.43 | 72.97 | -7.6 % |
| web | 2 | 3,800 | 45,000 | 509 | 23 | 1,839.38 | 1.13 % | 4.52 % | 7.47 | 165.22 | -51.6 % |

### By campaign
| ID | Campaign | Channel | Budget | Impressions | Clicks | Conversions | Revenue | CTR | Conversion rate | CPC | CPA | ROI |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| CMP002 | Promo Black Friday Email | email | 800 | 8,000 | 340 | 39 | 3,007.87 | 4.25 % | 11.47 % | 2.35 | 20.51 | +276.0 % |
| CMP001 | Newsletter Rentrée | email | 600 | 6,000 | 202 | 18 | 1,232.58 | 3.37 % | 8.91 % | 2.97 | 33.33 | +105.4 % |
| CMP004 | Facebook Retargeting | social | 1,200 | 12,000 | 317 | 24 | 1,556.69 | 2.64 % | 7.57 % | 3.79 | 50.00 | +29.7 % |
| CMP003 | Instagram Influenceurs | social | 1,500 | 15,000 | 292 | 13 | 938.14 | 1.95 % | 4.45 % | 5.14 | 115.38 | -37.5 % |
| CMP006 | Web Retargeting | web | 1,800 | 20,000 | 258 | 14 | 1,104.92 | 1.29 % | 5.43 % | 6.98 | 128.57 | -38.6 % |
| CMP005 | Google Display Automne | web | 2,000 | 25,000 | 251 | 9 | 734.46 | 1.00 % | 3.59 % | 7.97 | 222.22 | -63.3 % |

Ces valeurs viennent de `python try_analytics.py`, qui vérifie aussi chaque pipeline avec des comptages indépendants (« All cross-checks passed »).

## 5. Limitations
- Les indicateurs de coût utilisent le budget complet de la campaign, quelle que soit la période sélectionnée.
- Les rates calculés sur un petit nombre de clicks ne sont pas fiables statistiquement (par exemple 9 conversions pour CMP005).
- Les données sont simulées : les conclusions illustrent la méthode, pas de vrais résultats de marché.