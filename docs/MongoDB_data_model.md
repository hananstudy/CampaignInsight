# MongoDB data model - CampaignInsight

Base de données : `campaigninsight`, composée de 4 collections.

## 1. Le funnel

Une entreprise diffuse des publicités sur 3 channels (email, social, web). Chaque publicité affichée est stockée comme un event. Certaines personnes cliquent, et certaines d'entre elles achètent.

```
1000 people see the ad  >  30 click  >  3 buy
     (impressions)         (clicks)     (conversions)
CTR = 30/1000 = 3 %        conversion rate = 3/30 = 10 %
```

## 2. Les 4 collections (un exemple de document pour chacune)

```
campaigns     { _id: 'CMP001', name: 'Newsletter Rentrée', channel: 'email',
                budget: 600, start_date: ISODate(...), end_date: ISODate(...) }
impressions   { _id: 'IMP000001', campaign_id: 'CMP001', channel: 'email',
                user_id: 'U00123', timestamp: ISODate(...) }
clicks        { _id: 'CLK000001', impression_id: 'IMP000001', campaign_id: 'CMP001',
                channel: 'email', user_id: 'U00123', timestamp: ISODate(...) }
conversions   { _id: 'CNV000001', click_id: 'CLK000001', campaign_id: 'CMP001',
                channel: 'email', user_id: 'U00123', revenue: 49.90, timestamp: ISODate(...) }
```

Volume généré (seed 42) : 6 campaigns, 86 000 impressions, 1 660 clicks, 117 conversions.

## 3. Les références entre collections

```
campaigns      <--(campaign_id)--   impressions
                                    clicks        --(impression_id)-->  impressions
                                    conversions   --(click_id)-------->  clicks
```

Chaque click pointe vers l'impression qui l'a produit, et chaque conversion vers son click : le funnel est stocké sous forme de données.

## 4. Choix de conception

| Décision | Pourquoi | Prix à accepter |
|---|---|---|
| 4 collections | Chaque type d'event a ses propres champs et grandit à son rythme. | Les combiner demande `$unionWith` ou `$lookup`. |
| Referencing, pas embedding | Les impressions sont illimitées : les inclure dans une campaign dépasserait la limite de 16 MB par document. | Il faut une étape de type join. |
| `campaign_id` et `channel` copiés dans chaque event (denormalization) | Filtrer et grouper par channel sans aucun join. | Données dupliquées, gardées cohérentes par le générateur. |
| Vrais objets Date | Les filtres de période, les indexes et `$dateToString` ont besoin de vraies dates. | Aucun. |
| Schema validation (`$jsonSchema`) | MongoDB refuse les mauvaises données : channel inconnu, revenue négatif, texte à la place d'une date. | Insertions légèrement plus lentes. |

## 5. Indexes

| Collection | Index | Pourquoi |
|---|---|---|
| impressions, clicks, conversions | `campaign_time_idx` : compound (`campaign_id`, `timestamp`) | Accélère le filtre par campaign et par période : le plan d'exécution utilise IXSCAN au lieu de COLLSCAN. |
| impressions, clicks, conversions | `timestamp_idx` : (`timestamp`) | Accélère le filtre par période seule. |
| clicks | `impression_idx` : (`impression_id`) | Retrouver l'impression d'un click. |
| conversions | `click_idx` : (`click_id`) | Retrouver le click d'une conversion. |

## 6. Schema validation

Chaque collection possède des règles `$jsonSchema`. Exemple pour `campaigns` : les champs `name`, `channel`, `budget`, `start_date`, `end_date` sont obligatoires ; `channel` doit valoir `email`, `social` ou `web` ; `budget` est un nombre supérieur ou égal à 0 ; `start_date` et `end_date` sont de type `date`. Un document invalide est refusé par MongoDB.