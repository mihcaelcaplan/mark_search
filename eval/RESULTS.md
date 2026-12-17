# Evaluation: recall@25 on 79 sound-alike pairs

Index: 1,549,584 EUIPO applications (1,212,032 distinct texts). Targets planted as EVAL marks; no class filter.

| system | recall@25 | found | p50 ms | p95 ms | mean ms |
|---|---|---|---|---|---|
| full | 0.85 | 67/79 | 245 | 460 | 253 |
| full-ungrouped | 0.77 | 61/79 | 235 | 455 | 251 |
| en-only | 0.66 | 52/79 | 104 | 272 | 130 |
| trigram | 0.44 | 35/79 | 8 | 26 | 11 |
| dmetaphone | 0.66 | 52/79 | 1 | 4 | 2 |

## Recall@25 by category

| category | n | full | full-ungrouped | en-only | trigram | dmetaphone |
|---|---|---|---|---|---|---|
| en | 15 | 0.93 | 0.87 | 0.87 | 0.40 | 0.73 |
| de | 15 | 0.87 | 0.73 | 0.47 | 0.40 | 0.73 |
| fr | 12 | 0.83 | 0.83 | 0.33 | 0.25 | 0.50 |
| es | 5 | 0.80 | 0.80 | 0.40 | 0.20 | 0.40 |
| it | 4 | 0.75 | 0.75 | 0.50 | 0.25 | 0.50 |
| nl | 3 | 1.00 | 1.00 | 1.00 | 0.33 | 0.67 |
| numeral | 7 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| legal-suffix | 3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| translit | 2 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| compound | 3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| embedded | 4 | 0.50 | 0.25 | 0.75 | 0.25 | 0.50 |
| case-law | 6 | 0.50 | 0.17 | 0.50 | 0.17 | 0.17 |

## Per pair (rank of target; - = not in top 25)

| query | target | category | full | full-ungrouped | en-only | trigram | dmetaphone |
|---|---|---|---|---|---|---|---|
| KLEENEX | CLEANEX | en | 2 | 5 | 2 | - | - |
| ZARA | SARA | en | 6 | 16 | - | - | 14 |
| NIKE | NYKE | en | 2 | 12 | 2 | - | - |
| XEROX | ZEROX | en | 3 | 4 | 2 | - | 11 |
| COCA COLA | KOKA KOLA | en | 3 | 23 | 3 | - | - |
| NESCAFE | NESKAFE | en | 3 | 3 | 12 | 6 | 4 |
| LYCRA | LIKRA | en | 4 | 11 | 22 | - | 6 |
| QUIK | KWIK | en | 2 | 2 | 2 | - | 6 |
| KRISPY | CRISPY | en | 1 | 1 | 1 | 13 | 9 |
| SKECHERS | SKETCHERS | en | 2 | 6 | 2 | 8 | 8 |
| FONEBOOK | PHONEBOOK | en | 2 | 2 | 1 | 5 | 1 |
| LUCKY | LUCKIE | en | 7 | - | 6 | - | 10 |
| NIGHT OWL | NITE OWL | en | 1 | 1 | 1 | 1 | 1 |
| PEPSI | PEPSEE | en | 5 | 24 | 4 | 22 | 6 |
| GOOGLE | GUGEL | en | - | - | - | - | - |
| MEYER | MAIER | de | 7 | - | - | - | 19 |
| SCHMIDT | SCHMITT | de | 4 | 18 | 2 | 24 | 7 |
| PHOENIX | FÖNIX | de | - | - | - | - | - |
| QUELLE | KWELLE | de | 6 | 11 | 3 | - | 13 |
| FUCHS | FUX | de | - | - | - | - | 4 |
| VOGEL | FOGEL | de | 3 | 7 | 2 | - | 9 |
| WAGNER | VAGNER | de | 2 | 22 | - | 21 | 14 |
| KAISER | KEISER | de | 5 | - | 3 | - | 7 |
| JÄGER | JEGER | de | 4 | 18 | - | - | - |
| SCHWARZ | SCHWARTZ | de | 2 | 3 | - | 5 | 3 |
| TEEKANNE | TEKANNE | de | 2 | 8 | 2 | 2 | 2 |
| LÖWE | LOEWE | de | 4 | 6 | - | 25 | 7 |
| HEIDI | HAIDI | de | 2 | 12 | 2 | - | 5 |
| STEIN | SHTEIN | de | 3 | 9 | - | - | - |
| ZIEGLER | TSIEGLER | de | 3 | 7 | 24 | 8 | - |
| CHANEL | SHANEL | fr | 2 | 4 | 7 | - | 6 |
| LACOSTE | LAKOST | fr | 7 | 9 | 5 | - | 16 |
| PEUGEOT | PEJO | fr | - | - | - | - | - |
| RENAULT | RENO | fr | - | - | - | - | - |
| CHÂTEAU | CHATO | fr | 12 | 16 | - | - | 7 |
| HERMÈS | ERMES | fr | 3 | 16 | - | 22 | - |
| BEAUX ARTS | BO ARTS | fr | 2 | 2 | 2 | - | - |
| GIVENCHY | JIVENCHY | fr | 2 | 6 | - | 6 | 5 |
| AUCHAN | OCHAN | fr | 3 | 6 | - | - | 7 |
| CARREFOUR | KAREFOUR | fr | 2 | 3 | - | - | - |
| BOUCHERON | BOUCHRON | fr | 3 | 9 | 19 | 2 | 2 |
| ÉCLAT | EKLA | fr | 14 | 24 | - | - | - |
| CERVEZA | SERVESA | es | 4 | 8 | 3 | - | - |
| LLAMA | YAMA | es | - | - | - | - | - |
| VACA | BACA | es | 3 | 3 | - | - | - |
| GIGANTE | JIGANTE | es | 3 | 11 | 23 | 16 | 15 |
| QUESO | KESO | es | 3 | 5 | - | - | 8 |
| CIAO | CHAO | it | 2 | 21 | - | - | 12 |
| GNOCCHI | NIOKKI | it | - | - | - | - | - |
| BRUSCHETTA | BRUSKETTA | it | 2 | 3 | 24 | 15 | - |
| GELATI | JELATI | it | 2 | 2 | 2 | - | 7 |
| HEINEKEN | HAINEKEN | nl | 2 | 10 | 2 | 4 | 3 |
| IJSBEER | EISBEER | nl | 1 | 1 | 1 | - | 1 |
| DIJK | DEIK | nl | 4 | 4 | 4 | - | - |
| 4YOU | FOR YOU | numeral | 1 | 1 | 1 | 1 | 1 |
| B4 SUNSET | BEFORE SUNSET | numeral | 1 | 1 | 1 | 1 | 1 |
| TOYS R US | TOYS ARE US | numeral | 1 | 1 | 1 | 1 | 1 |
| ONE4ALL | ONE FOR ALL | numeral | 2 | 8 | 2 | 3 | 2 |
| 7UP | SEVEN UP | numeral | 1 | 1 | 1 | 1 | 1 |
| M&M | M AND M | numeral | 1 | 1 | 1 | 1 | 1 |
| FOREVER 21 | 4EVER TWENTY ONE | numeral | 1 | 1 | 1 | 1 | 1 |
| SANTEX GMBH | SANTECS | legal-suffix | 12 | 25 | 8 | 18 | 10 |
| ALPINA AG | ALPINA | legal-suffix | 1 | 1 | 1 | 1 | 1 |
| NORDLICHT LTD | NORDLIGHT | legal-suffix | 2 | 5 | 3 | 3 | 3 |
| МОСКВА | MOSKVA | translit | 1 | 1 | 1 | 1 | 1 |
| ΑΘΗΝΑ | ATHENA | translit | 1 | 1 | 1 | 1 | 1 |
| CLICKRIDERS | CLICK RYDERS | compound | 2 | 2 | 2 | 2 | 2 |
| WEMAKEVR | WE MAKE VR | compound | 1 | 1 | 1 | 1 | 1 |
| SUNFLOWER | SUN FLOUR | compound | 4 | 12 | 4 | 16 | 12 |
| KLEENEX | KLEENEX ULTRA SOFT | embedded | 23 | - | 13 | - | 7 |
| ZARA | ZARA HOME | embedded | - | - | 12 | - | - |
| ARTHUR | ARTHUR ET FELICIE | embedded | - | - | - | - | - |
| MATRATZEN | MATRATZEN MARKT CONCORD | embedded | 10 | 12 | 6 | 7 | 4 |
| LLOYD | LOINTS | case-law | - | - | - | - | - |
| SIR | ZIRH | case-law | 19 | - | 17 | - | - |
| PICASSO | PICARO | case-law | 14 | - | 9 | - | - |
| MUNDICOR | MUNDICOLOR | case-law | 10 | 12 | 7 | 2 | 2 |
| MYSTERY | MIXERY | case-law | - | - | - | - | - |
| HOOLIGAN | OLLY GAN | case-law | - | - | - | - | - |
